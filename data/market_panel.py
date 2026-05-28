"""
Panel price reader backed by the all-stock summary table.
"""
from __future__ import annotations

from dataclasses import dataclass
import os
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Optional

import pandas as pd

from config import get_config
from core.exceptions import DataSourceError, DataValidationError, PriceDataError, StrategyError
from .local_source import _coerce_trade_date_series
from .mysql_support import _get_mysql_engine, _quote_sql_identifier
from .trade_calendar import _parse_date_yyyymmdd_or_iso


ConfigLoader = Callable[[], object]
PanelFeatureFunction = Callable[[pd.DataFrame], pd.DataFrame]
PanelSignalFunction = Callable[[pd.DataFrame], pd.DataFrame]

DEFAULT_SUMMARY_TABLE = "stock_daily_all"
PANEL_SOURCE_OFF = "off"
PANEL_SOURCE_SUMMARY_TABLE = "summary_table"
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
    "auto": PANEL_SOURCE_AUTO,
}

_BASE_PANEL_COLUMNS = ("trade_date", "stock_code", "open", "high", "low", "close", "volume")


@dataclass(frozen=True)
class PanelPreloadResult:
    panel: pd.DataFrame
    frames_by_stock: dict[str, pd.DataFrame]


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


def _resolve_cfg(cfg=None, *, config_loader: ConfigLoader | None = None):
    if cfg is not None:
        return cfg
    loader = config_loader or get_config
    return loader()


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
    required = {"trade_date", "stock_code"}
    missing = sorted(required - set(df.columns), key=str.casefold)
    if missing:
        raise DataValidationError(f"panel 行情缺少列: {missing}")

    out = df.copy()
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

    out.sort_values(["stock_code", "trade_date"], kind="mergesort", inplace=True)
    return out.reset_index(drop=True)


def read_price_panel_from_summary_table(
    stock_codes: Iterable[str],
    *,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    columns: Iterable[str] | None = None,
    table_name: str | None = None,
    batch_codes: int | None = None,
    cfg=None,
    config_loader: ConfigLoader | None = None,
) -> pd.DataFrame:
    cfg = _resolve_cfg(cfg, config_loader=config_loader)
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


def split_panel_by_stock(panel: pd.DataFrame) -> dict[str, pd.DataFrame]:
    if panel is None or panel.empty:
        return {}
    if "stock_code" not in panel.columns or "trade_date" not in panel.columns:
        raise DataValidationError("split_panel_by_stock 需要 stock_code/trade_date 列")

    out: dict[str, pd.DataFrame] = {}
    work = _normalize_panel_frame(panel)
    for code, grp in work.groupby("stock_code", sort=False):
        code_text = str(code).strip().upper()
        if not code_text:
            continue
        out[code_text] = grp.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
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
    cfg=None,
    config_loader: ConfigLoader | None = None,
) -> dict[str, pd.DataFrame]:
    panel = read_price_panel_from_summary_table(
        stock_codes,
        start_date=start_date,
        end_date=end_date,
        columns=columns,
        table_name=table_name,
        batch_codes=batch_codes,
        cfg=cfg,
        config_loader=config_loader,
    )
    panel = _build_panel_features_if_available(panel, strategy=strategy)
    return PanelPreloadResult(panel=panel, frames_by_stock=split_panel_by_stock(panel))


def preload_panel_ohlcv_frames(
    stock_codes: Iterable[str],
    *,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    columns: Iterable[str] | None = None,
    table_name: str | None = None,
    batch_codes: int | None = None,
    strategy=None,
    cfg=None,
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
        cfg=cfg,
        config_loader=config_loader,
    ).frames_by_stock


__all__ = [
    "DEFAULT_SUMMARY_TABLE",
    "PANEL_SOURCE_AUTO",
    "PANEL_SOURCE_OFF",
    "PANEL_SOURCE_SUMMARY_TABLE",
    "PanelPreloadResult",
    "_build_panel_features_if_available",
    "_build_panel_signals_if_available",
    "panel_batch_codes_from_env",
    "panel_enabled_from_env",
    "panel_read_workers_from_env",
    "panel_source_from_env",
    "preload_panel_ohlcv_frames",
    "preload_panel_ohlcv_result",
    "read_price_panel_from_summary_table",
    "split_panel_by_stock",
    "summary_table_from_env",
]
