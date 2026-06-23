"""
Panel price reader backed by the all-stock summary table.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import time
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Optional

import pandas as pd

from core.exceptions import ConfigurationError, DataSourceError, DataValidationError, PriceDataError, StrategyError
from core.strategy_protocol import PanelFeatureFunction, PanelSignalFunction
from .local_source import _coerce_trade_date_series
from .mysql_support import _get_mysql_engine, _quote_sql_identifier
from .trade_calendar import _parse_date_yyyymmdd_or_iso


ConfigLoader = Callable[[], object]

DEFAULT_SUMMARY_TABLE = "stock_daily_all"
DEFAULT_PANEL_PARQUET_PATH = "data/panel_cache/stock_daily"
PANEL_SOURCE_OFF = "off"
PANEL_SOURCE_SUMMARY_TABLE = "summary_table"
PANEL_SOURCE_PARQUET = "parquet"
PANEL_SOURCE_AUTO = "auto"
_PANEL_SOURCE_ALIASES = {
    "": PANEL_SOURCE_OFF,
    "0": PANEL_SOURCE_OFF,
    "false": PANEL_SOURCE_OFF,
    "no": PANEL_SOURCE_OFF,
    "off": PANEL_SOURCE_OFF,
    "none": PANEL_SOURCE_OFF,
    "1": PANEL_SOURCE_SUMMARY_TABLE,
    "true": PANEL_SOURCE_SUMMARY_TABLE,
    "yes": PANEL_SOURCE_SUMMARY_TABLE,
    "on": PANEL_SOURCE_SUMMARY_TABLE,
    "summary": PANEL_SOURCE_SUMMARY_TABLE,
    "summary_table": PANEL_SOURCE_SUMMARY_TABLE,
    "panel": PANEL_SOURCE_SUMMARY_TABLE,
    "parquet": PANEL_SOURCE_PARQUET,
    "columnar": PANEL_SOURCE_PARQUET,
    "auto": PANEL_SOURCE_AUTO,
}

_BASE_PANEL_COLUMNS = ("trade_date", "stock_code", "open", "high", "low", "close", "volume")
_PANEL_SORTED_ATTR = "_sorted_stock_code_trade_date"


@dataclass(frozen=True)
class PanelPreloadResult:
    panel: pd.DataFrame
    frames_by_stock: dict[str, pd.DataFrame]
    stage_timings_sec: dict[str, float] | None = None


def _cfg_panel(cfg=None):
    return getattr(cfg, "panel", None) if cfg is not None else None


def panel_source_from_env(cfg=None) -> str:
    panel = _cfg_panel(cfg)
    if panel is not None and hasattr(panel, "source"):
        raw = str(getattr(panel, "source", "") or "").strip().lower()
    else:
        raw = str(os.environ.get("PRICE_PANEL_SOURCE") or "").strip().lower()
    return _PANEL_SOURCE_ALIASES.get(raw, PANEL_SOURCE_OFF)


def panel_enabled_from_env(cfg=None) -> bool:
    return panel_source_from_env(cfg) != PANEL_SOURCE_OFF


def summary_table_from_env(default: str = DEFAULT_SUMMARY_TABLE, cfg=None) -> str:
    panel = _cfg_panel(cfg)
    if panel is not None and hasattr(panel, "table"):
        return str(getattr(panel, "table", "") or default).strip() or default
    return str(os.environ.get("PRICE_PANEL_TABLE") or default).strip() or default


def panel_path_from_env(default: str = DEFAULT_PANEL_PARQUET_PATH, cfg=None) -> str:
    panel = _cfg_panel(cfg)
    if panel is not None and hasattr(panel, "path"):
        return str(getattr(panel, "path", "") or default).strip() or default
    return str(os.environ.get("PRICE_PANEL_PATH") or default).strip() or default


def panel_batch_codes_from_env(default: int = 0, cfg=None) -> int:
    panel = _cfg_panel(cfg)
    if panel is not None and hasattr(panel, "batch_codes"):
        return max(0, int(getattr(panel, "batch_codes", default) or 0))
    raw = str(os.environ.get("PRICE_PANEL_BATCH_CODES") or "").strip()
    if not raw:
        return int(default)
    try:
        return max(0, int(raw))
    except ValueError:
        raise DataValidationError(f"PRICE_PANEL_BATCH_CODES 无法解析为整数: {raw!r}") from None


def panel_read_workers_from_env(default: int = 1, cfg=None) -> int:
    panel = _cfg_panel(cfg)
    if panel is not None and hasattr(panel, "read_workers"):
        return max(1, int(getattr(panel, "read_workers", default) or default))
    raw = str(os.environ.get("PRICE_PANEL_READ_WORKERS") or "").strip()
    if not raw:
        return max(1, int(default))
    try:
        return max(1, int(raw))
    except ValueError:
        raise DataValidationError(f"PRICE_PANEL_READ_WORKERS 无法解析为整数: {raw!r}") from None


def _resolve_cfg(*, cfg, config_loader: ConfigLoader | None = None):
    if cfg is not None:
        return cfg
    if config_loader is not None:
        return config_loader()
    raise ConfigurationError("data.market_panel 需要显式传入 cfg。")


def _clean_stock_codes(stock_codes: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for raw in stock_codes:
        code = str(raw or "").strip().upper()
        if not code or code in seen:
            continue
        seen.add(code)
        out.append(code)
    return out


def _normalize_requested_columns(columns: Iterable[str] | None) -> list[str]:
    requested = list(_BASE_PANEL_COLUMNS)
    if columns is not None:
        requested.extend(str(col).strip() for col in columns if str(col).strip())

    out: list[str] = []
    seen: set[str] = set()
    for col in requested:
        name = str(col).strip()
        if name.lower() == "ts_code":
            name = "stock_code"
        key = name.casefold()
        if not name or key in seen:
            continue
        _quote_sql_identifier(name, kind="column")
        seen.add(key)
        out.append(name)
    return out


def _chunk_codes(codes: list[str], batch_size: int) -> Iterable[list[str]]:
    if batch_size <= 0:
        yield codes
        return
    for idx in range(0, len(codes), batch_size):
        yield codes[idx:idx + batch_size]


def _build_panel_query(
    *,
    table_name: str,
    columns: list[str],
    has_volume: bool,
    start_date: Optional[str],
    end_date: Optional[str],
) -> tuple[str, dict[str, object]]:
    table_ident = _quote_sql_identifier(table_name, kind="table")
    select_exprs: list[str] = []
    for col in columns:
        col_ident = _quote_sql_identifier(col, kind="column")
        if col == "volume" and not has_volume:
            select_exprs.append(f"`vol` AS {col_ident}")
            continue
        select_exprs.append(col_ident)

    where = ["`stock_code` IN :stock_codes"]
    params: dict[str, object] = {}
    start_ts = _parse_date_yyyymmdd_or_iso(start_date)
    end_ts = _parse_date_yyyymmdd_or_iso(end_date)
    if start_ts is not None:
        where.append("`trade_date` >= :start_date")
        params["start_date"] = start_ts.strftime("%Y%m%d")
    if end_ts is not None:
        where.append("`trade_date` < :end_excl")
        params["end_excl"] = (end_ts + pd.Timedelta(days=1)).strftime("%Y%m%d")

    query = (
        f"SELECT {', '.join(select_exprs)} "
        f"FROM {table_ident} "
        f"WHERE {' AND '.join(where)} "
        f"ORDER BY `stock_code`, `trade_date`"
    )
    return query, params


def _table_columns(engine, *, db_name: str, table_name: str) -> set[str]:
    from sqlalchemy import text

    query = text(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = :db_name
          AND table_name = :table_name
        """
    )
    with engine.connect() as conn:
        rows = conn.execute(query, {"db_name": db_name, "table_name": table_name}).fetchall()
    return {str(row[0]).lower() for row in rows}


def _available_panel_columns(
    *,
    requested_columns: list[str],
    table_columns: set[str],
) -> tuple[list[str], bool]:
    has_volume = "volume" in table_columns
    has_vol = "vol" in table_columns
    out: list[str] = []
    missing: list[str] = []
    for col in requested_columns:
        key = col.lower()
        if key in table_columns:
            out.append(col)
            continue
        if key == "volume" and has_vol:
            out.append(col)
            continue
        missing.append(col)
    if missing:
        raise DataValidationError(f"summary table 缺少请求列: {missing}")
    return out, has_volume


def _normalize_panel_frame(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    out = df.copy()
    if "stock_code" not in out.columns and "ts_code" in out.columns:
        out["stock_code"] = out["ts_code"]
    required = {"trade_date", "stock_code"}
    missing = sorted(required - set(out.columns), key=str.casefold)
    if missing:
        raise DataValidationError(f"panel 行情缺少列: {missing}")

    out["stock_code"] = out["stock_code"].astype(str).str.strip().str.upper()
    out["trade_date"] = _coerce_trade_date_series(out["trade_date"])
    if out["trade_date"].isna().any():
        bad = out.loc[out["trade_date"].isna()].head(5).to_dict(orient="records")
        raise DataValidationError(f"panel 行情 trade_date 存在 NaT: {bad}")

    if "volume" not in out.columns and "vol" in out.columns:
        out["volume"] = out["vol"]
    numeric_cols = [col for col in ("open", "high", "low", "close", "volume", "vol", "amount") if col in out.columns]
    for col in numeric_cols:
        out[col] = pd.to_numeric(out[col], errors="coerce")
    out = _drop_incomplete_ohlcv_rows(out)
    if out.empty:
        out.attrs[_PANEL_SORTED_ATTR] = True
        return out.reset_index(drop=True)

    out.sort_values(["stock_code", "trade_date"], kind="mergesort", inplace=True)
    out = out.reset_index(drop=True)
    out.attrs[_PANEL_SORTED_ATTR] = True
    return out


def _drop_incomplete_ohlcv_rows(df: pd.DataFrame) -> pd.DataFrame:
    required_cols = [col for col in ("open", "high", "low", "close", "volume") if col in df.columns]
    if not required_cols:
        return df

    invalid_mask = pd.Series(False, index=df.index, dtype=bool)
    for col in required_cols:
        invalid_mask = invalid_mask | df[col].isna()
    if not bool(invalid_mask.any()):
        return df
    return df.loc[~invalid_mask].copy()


def read_price_panel_from_summary_table(
    stock_codes: Iterable[str],
    *,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    columns: Iterable[str] | None = None,
    table_name: str | None = None,
    batch_codes: int | None = None,
    cfg,
    config_loader: ConfigLoader | None = None,
) -> pd.DataFrame:
    cfg = _resolve_cfg(cfg=cfg, config_loader=config_loader)
    db_name = str(getattr(cfg.mysql, "stock_db", "") or "").strip()
    if not db_name:
        raise DataSourceError("mysql.stock_db 为空，无法读取 summary table panel")

    codes = _clean_stock_codes(stock_codes)
    if not codes:
        return pd.DataFrame(columns=list(_BASE_PANEL_COLUMNS))

    table = table_name or summary_table_from_env(cfg=cfg)
    _quote_sql_identifier(table, kind="table")
    requested = _normalize_requested_columns(columns)
    batch_size = panel_batch_codes_from_env(cfg=cfg) if batch_codes is None else max(0, int(batch_codes))

    engine = _get_mysql_engine(db_name, cfg=cfg)
    table_cols = _table_columns(engine, db_name=db_name, table_name=table)
    if not table_cols:
        raise PriceDataError(f"summary table 不存在或没有列: {db_name}.{table}")
    query_cols, has_volume = _available_panel_columns(requested_columns=requested, table_columns=table_cols)
    query, base_params = _build_panel_query(
        table_name=table,
        columns=query_cols,
        has_volume=has_volume,
        start_date=start_date,
        end_date=end_date,
    )

    from sqlalchemy import bindparam, text

    stmt = text(query).bindparams(bindparam("stock_codes", expanding=True))
    chunks = list(_chunk_codes(codes, batch_size))
    read_workers = panel_read_workers_from_env(cfg=cfg)
    if batch_size <= 0 or len(chunks) <= 1:
        read_workers = 1

    def _read_chunk(chunk: list[str]) -> pd.DataFrame:
        params = dict(base_params)
        params["stock_codes"] = chunk
        return pd.read_sql(stmt, con=engine, params=params)

    frames: list[pd.DataFrame] = []
    if read_workers <= 1:
        for chunk in chunks:
            frame = _read_chunk(chunk)
            if not frame.empty:
                frames.append(frame)
    else:
        with ThreadPoolExecutor(max_workers=read_workers) as pool:
            futures = [pool.submit(_read_chunk, chunk) for chunk in chunks]
            for fut in as_completed(futures):
                frame = fut.result()
                if not frame.empty:
                    frames.append(frame)

    if not frames:
        return pd.DataFrame(columns=query_cols)
    return _normalize_panel_frame(pd.concat(frames, ignore_index=True))


def _resolve_panel_path(raw_path: str | os.PathLike[str] | None, *, cfg) -> Path:
    raw = str(raw_path or panel_path_from_env(cfg=cfg)).strip()
    path = Path(raw)
    if path.is_absolute():
        return path
    repo_root = getattr(cfg, "repo_root", None)
    if repo_root is None:
        paths = getattr(cfg, "paths", None)
        repo_root = getattr(paths, "repo_root", None)
    base = Path(repo_root) if repo_root is not None else Path.cwd()
    return (base / path).resolve()


def _panel_manifest_path(panel_path: Path) -> Path:
    if panel_path.suffix.lower() == ".parquet":
        return panel_path.with_suffix(".manifest.json")
    return panel_path.with_name(f"{panel_path.name}.manifest.json")


def _load_panel_manifest(panel_path: Path) -> dict[str, object] | None:
    manifest_path = _panel_manifest_path(panel_path)
    if not manifest_path.exists():
        return None
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise DataValidationError(f"Parquet panel manifest 无法读取: {manifest_path}; {exc}") from exc
    if not isinstance(payload, dict):
        raise DataValidationError(f"Parquet panel manifest 格式无效: {manifest_path}")
    return payload


def _validate_panel_manifest(
    panel_path: Path,
    *,
    start_date: Optional[str],
    end_date: Optional[str],
    required_columns: list[str],
) -> None:
    manifest = _load_panel_manifest(panel_path)
    if manifest is None:
        raise DataValidationError(f"Parquet panel 缺少 manifest: {_panel_manifest_path(panel_path)}")
    duplicate_keys = int(manifest.get("duplicate_keys") or 0)
    if duplicate_keys:
        raise DataValidationError(f"Parquet panel manifest 显示存在重复主键: {duplicate_keys}")
    rows = int(manifest.get("rows") or 0)
    stocks = int(manifest.get("stocks") or 0)
    if rows <= 0 or stocks <= 0:
        raise DataValidationError(f"Parquet panel manifest 行数/股票数无效: rows={rows} stocks={stocks}")
    columns = {str(col).strip().casefold() for col in manifest.get("columns") or []}
    missing = [col for col in required_columns if col.casefold() not in columns]
    if missing:
        raise DataValidationError(f"Parquet panel manifest 缺少请求列: {missing}")

    min_ts = _parse_date_yyyymmdd_or_iso(manifest.get("min_trade_date"))
    max_ts = _parse_date_yyyymmdd_or_iso(manifest.get("max_trade_date"))
    start_ts = _parse_date_yyyymmdd_or_iso(start_date)
    end_ts = _parse_date_yyyymmdd_or_iso(end_date)
    if start_ts is not None and min_ts is not None and min_ts > start_ts:
        raise DataValidationError(
            f"Parquet panel manifest 起始日期不足: min_trade_date={min_ts.date()} start_date={start_ts.date()}"
        )
    if start_ts is not None and max_ts is not None and max_ts < start_ts:
        raise DataValidationError(
            f"Parquet panel manifest 已过期: max_trade_date={max_ts.date()} start_date={start_ts.date()}"
        )


def _filter_panel_frame(
    panel: pd.DataFrame,
    *,
    stock_codes: list[str],
    start_date: Optional[str],
    end_date: Optional[str],
) -> pd.DataFrame:
    if panel.empty:
        return panel
    out = panel
    if stock_codes:
        code_set = set(stock_codes)
        out = out[out["stock_code"].isin(code_set)]
    start_ts = _parse_date_yyyymmdd_or_iso(start_date)
    end_ts = _parse_date_yyyymmdd_or_iso(end_date)
    if start_ts is not None:
        out = out[out["trade_date"].ge(start_ts)]
    if end_ts is not None:
        out = out[out["trade_date"].le(end_ts)]
    return out


def _read_parquet_with_pyarrow_dataset(
    *,
    panel_path: Path,
    columns: list[str],
    stock_codes: list[str],
    start_date: Optional[str],
    end_date: Optional[str],
) -> pd.DataFrame:
    import pyarrow as pa
    import pyarrow.dataset as ds

    dataset = ds.dataset(str(panel_path), format="parquet", partitioning="hive")
    schema_names = set(dataset.schema.names)
    requested = [col for col in columns if col in schema_names]
    if len(requested) != len(columns):
        if "volume" not in columns or "vol" not in schema_names:
            missing = sorted(set(columns) - schema_names, key=str.casefold)
            raise DataValidationError(f"Parquet panel 缺少请求列: {missing}")
        requested = ["vol" if col == "volume" and col not in schema_names else col for col in columns]

    filters = []
    start_ts = _parse_date_yyyymmdd_or_iso(start_date)
    end_ts = _parse_date_yyyymmdd_or_iso(end_date)
    if "year" in schema_names and (start_ts is not None or end_ts is not None):
        if start_ts is not None:
            filters.append(ds.field("year") >= int(start_ts.year))
        if end_ts is not None:
            filters.append(ds.field("year") <= int(end_ts.year))
    if "trade_date" in schema_names and (start_ts is not None or end_ts is not None):
        trade_date_type = dataset.schema.field("trade_date").type
        if pa.types.is_timestamp(trade_date_type):
            if start_ts is not None:
                filters.append(ds.field("trade_date") >= pa.scalar(start_ts.to_pydatetime(), type=trade_date_type))
            if end_ts is not None:
                filters.append(ds.field("trade_date") <= pa.scalar(end_ts.to_pydatetime(), type=trade_date_type))
        elif pa.types.is_date(trade_date_type):
            if start_ts is not None:
                filters.append(ds.field("trade_date") >= pa.scalar(start_ts.date(), type=trade_date_type))
            if end_ts is not None:
                filters.append(ds.field("trade_date") <= pa.scalar(end_ts.date(), type=trade_date_type))
        elif pa.types.is_string(trade_date_type):
            if start_ts is not None:
                filters.append(ds.field("trade_date") >= start_ts.strftime("%Y%m%d"))
            if end_ts is not None:
                filters.append(ds.field("trade_date") <= end_ts.strftime("%Y%m%d"))
    if "stock_code" in schema_names and stock_codes:
        code_values = sorted(
            {variant for code in stock_codes for variant in (str(code), str(code).upper(), str(code).lower())},
            key=str.casefold,
        )
        filters.append(ds.field("stock_code").isin(code_values))

    filter_expr = None
    for expr in filters:
        filter_expr = expr if filter_expr is None else filter_expr & expr

    table = dataset.to_table(columns=requested, filter=filter_expr)
    if table.num_rows == 0:
        return pd.DataFrame(columns=columns)
    return table.to_pandas()


def _read_parquet_with_pandas(
    *,
    panel_path: Path,
    columns: list[str],
) -> pd.DataFrame:
    try:
        return pd.read_parquet(panel_path, columns=columns)
    except ValueError as exc:
        if "volume" not in columns:
            raise DataValidationError(f"Parquet panel 缺少请求列或无法读取: {panel_path}; {exc}") from exc
        fallback_columns = ["vol" if col == "volume" else col for col in columns]
        try:
            return pd.read_parquet(panel_path, columns=fallback_columns)
        except Exception as fallback_exc:
            raise DataValidationError(
                f"Parquet panel 缺少请求列或无法读取: {panel_path}; {fallback_exc}"
            ) from fallback_exc


def read_price_panel_from_parquet(
    stock_codes: Iterable[str],
    *,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    columns: Iterable[str] | None = None,
    path: str | os.PathLike[str] | None = None,
    cfg,
    config_loader: ConfigLoader | None = None,
) -> pd.DataFrame:
    cfg = _resolve_cfg(cfg=cfg, config_loader=config_loader)
    codes = _clean_stock_codes(stock_codes)
    if not codes:
        return pd.DataFrame(columns=list(_BASE_PANEL_COLUMNS))

    panel_path = _resolve_panel_path(path, cfg=cfg)
    if not panel_path.exists():
        raise DataSourceError(f"Parquet panel 路径不存在: {panel_path}")

    requested = _normalize_requested_columns(columns)
    _validate_panel_manifest(
        panel_path,
        start_date=start_date,
        end_date=end_date,
        required_columns=requested,
    )
    try:
        raw = _read_parquet_with_pyarrow_dataset(
            panel_path=panel_path,
            columns=requested,
            stock_codes=codes,
            start_date=start_date,
            end_date=end_date,
        )
    except ImportError as exc:
        raise DataSourceError(f"读取 Parquet panel 需要 pyarrow 或 fastparquet: {exc}") from exc
    except DataValidationError:
        raise
    except Exception as exc:
        try:
            raw = _read_parquet_with_pandas(panel_path=panel_path, columns=requested)
        except ImportError as import_exc:
            raise DataSourceError(f"读取 Parquet panel 需要 pyarrow 或 fastparquet: {import_exc}") from import_exc
        except DataValidationError:
            raise
        except Exception as fallback_exc:
            raise DataSourceError(f"读取 Parquet panel 失败: {panel_path}; {fallback_exc}") from fallback_exc

    if raw.empty:
        return pd.DataFrame(columns=list(_BASE_PANEL_COLUMNS))
    panel = _normalize_panel_frame(raw)
    filtered = _filter_panel_frame(
        panel,
        stock_codes=codes,
        start_date=start_date,
        end_date=end_date,
    )
    if filtered is not panel or not isinstance(filtered.index, pd.RangeIndex):
        filtered = filtered.reset_index(drop=True)
    return filtered.copy()


def read_price_panel(
    stock_codes: Iterable[str],
    *,
    source: str | None = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    columns: Iterable[str] | None = None,
    table_name: str | None = None,
    path: str | os.PathLike[str] | None = None,
    batch_codes: int | None = None,
    cfg,
    config_loader: ConfigLoader | None = None,
) -> pd.DataFrame:
    cfg = _resolve_cfg(cfg=cfg, config_loader=config_loader)
    panel_source = panel_source_from_env(cfg) if source is None else _PANEL_SOURCE_ALIASES.get(str(source).strip().lower(), PANEL_SOURCE_OFF)
    if panel_source == PANEL_SOURCE_PARQUET:
        return read_price_panel_from_parquet(
            stock_codes,
            start_date=start_date,
            end_date=end_date,
            columns=columns,
            path=path,
            cfg=cfg,
        )
    if panel_source == PANEL_SOURCE_AUTO:
        panel_path = _resolve_panel_path(path, cfg=cfg)
        if panel_path.exists():
            return read_price_panel_from_parquet(
                stock_codes,
                start_date=start_date,
                end_date=end_date,
                columns=columns,
                path=panel_path,
                cfg=cfg,
            )
        return read_price_panel_from_summary_table(
            stock_codes,
            start_date=start_date,
            end_date=end_date,
            columns=columns,
            table_name=table_name,
            batch_codes=batch_codes,
            cfg=cfg,
        )
    if panel_source == PANEL_SOURCE_SUMMARY_TABLE:
        return read_price_panel_from_summary_table(
            stock_codes,
            start_date=start_date,
            end_date=end_date,
            columns=columns,
            table_name=table_name,
            batch_codes=batch_codes,
            cfg=cfg,
        )
    raise DataSourceError(f"未启用 panel source，无法读取 panel: {panel_source}")


def split_panel_by_stock(panel: pd.DataFrame, *, assume_normalized: bool = False) -> dict[str, pd.DataFrame]:
    if panel is None or panel.empty:
        return {}
    if "stock_code" not in panel.columns or "trade_date" not in panel.columns:
        raise DataValidationError("split_panel_by_stock 需要 stock_code/trade_date 列")

    out: dict[str, pd.DataFrame] = {}
    work = panel if assume_normalized else _normalize_panel_frame(panel)
    for code, grp in work.groupby("stock_code", sort=False):
        code_text = str(code).strip().upper()
        if not code_text:
            continue
        out[code_text] = grp.reset_index(drop=True)
    return out


def _build_panel_features_if_available(
    panel: pd.DataFrame,
    *,
    strategy,
) -> pd.DataFrame:
    if strategy is None:
        return panel
    hook = getattr(strategy, "build_panel_features", None)
    if not callable(hook):
        return panel
    enriched = hook(panel)
    if not isinstance(enriched, pd.DataFrame):
        raise StrategyError("build_panel_features(panel) 必须返回 pandas.DataFrame")
    if "trade_date" not in enriched.columns or "stock_code" not in enriched.columns:
        raise StrategyError("build_panel_features(panel) 返回值缺少 trade_date/stock_code 列")
    if enriched.attrs.get(_PANEL_SORTED_ATTR) is True:
        return enriched
    return _normalize_panel_frame(enriched)


def _build_panel_signals_if_available(
    panel: pd.DataFrame,
    *,
    strategy,
) -> pd.DataFrame | None:
    if strategy is None:
        return None
    hook = getattr(strategy, "build_panel_signals", None)
    if not callable(hook):
        return None
    signals = hook(panel)
    if not isinstance(signals, pd.DataFrame):
        raise StrategyError("build_panel_signals(panel) 必须返回 pandas.DataFrame")
    if "trade_date" not in signals.columns or "stock_code" not in signals.columns:
        raise StrategyError("build_panel_signals(panel) 返回值缺少 trade_date/stock_code 列")
    if "direction" not in signals.columns:
        raise StrategyError("build_panel_signals(panel) 返回值缺少 direction 列")
    if signals.attrs.get(_PANEL_SORTED_ATTR) is True:
        return signals
    return _normalize_panel_frame(signals)


def preload_panel_ohlcv_result(
    stock_codes: Iterable[str],
    *,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    columns: Iterable[str] | None = None,
    table_name: str | None = None,
    batch_codes: int | None = None,
    strategy=None,
    split_frames: bool = True,
    cfg,
    config_loader: ConfigLoader | None = None,
) -> PanelPreloadResult:
    timings: dict[str, float] = {}
    started = time.perf_counter()
    panel = read_price_panel(
        stock_codes,
        start_date=start_date,
        end_date=end_date,
        columns=columns,
        table_name=table_name,
        batch_codes=batch_codes,
        cfg=cfg,
        config_loader=config_loader,
    )
    timings["panel_read_price_panel"] = time.perf_counter() - started

    started = time.perf_counter()
    panel = _build_panel_features_if_available(panel, strategy=strategy)
    timings["panel_build_features"] = time.perf_counter() - started

    frames: dict[str, pd.DataFrame]
    if split_frames:
        started = time.perf_counter()
        frames = split_panel_by_stock(panel, assume_normalized=True)
        timings["panel_split_by_stock"] = time.perf_counter() - started
    else:
        frames = {}
        timings["panel_split_by_stock"] = 0.0

    return PanelPreloadResult(panel=panel, frames_by_stock=frames, stage_timings_sec=timings)


def preload_panel_ohlcv_frames(
    stock_codes: Iterable[str],
    *,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    columns: Iterable[str] | None = None,
    table_name: str | None = None,
    batch_codes: int | None = None,
    strategy=None,
    cfg,
    config_loader: ConfigLoader | None = None,
) -> dict[str, pd.DataFrame]:
    return preload_panel_ohlcv_result(
        stock_codes,
        start_date=start_date,
        end_date=end_date,
        columns=columns,
        table_name=table_name,
        batch_codes=batch_codes,
        strategy=strategy,
        split_frames=True,
        cfg=cfg,
        config_loader=config_loader,
    ).frames_by_stock


__all__ = [
    "DEFAULT_SUMMARY_TABLE",
    "DEFAULT_PANEL_PARQUET_PATH",
    "PANEL_SOURCE_AUTO",
    "PANEL_SOURCE_OFF",
    "PANEL_SOURCE_PARQUET",
    "PANEL_SOURCE_SUMMARY_TABLE",
    "PanelPreloadResult",
    "_build_panel_features_if_available",
    "_build_panel_signals_if_available",
    "_panel_manifest_path",
    "panel_batch_codes_from_env",
    "panel_enabled_from_env",
    "panel_path_from_env",
    "panel_read_workers_from_env",
    "panel_source_from_env",
    "preload_panel_ohlcv_frames",
    "preload_panel_ohlcv_result",
    "read_price_panel",
    "read_price_panel_from_parquet",
    "read_price_panel_from_summary_table",
    "split_panel_by_stock",
    "summary_table_from_env",
]
