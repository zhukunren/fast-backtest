"""
Market data readers (daily bars, THS index data, members).
"""
from __future__ import annotations

import errno
import logging
import os
from pathlib import Path
from typing import Callable, Iterable, Optional

import pandas as pd

from core.dataframe_schema import normalize_price_frame
from core.exceptions import ConfigurationError, DataSourceError, DataValidationError, PriceCacheError, PriceDataError
from core.caching.price_l2 import (
    PriceParquetL2Cache,
    default_price_l2_cache_dir,
    price_l2_cache_enabled_from_env,
    price_l2_cache_write_enabled_from_env,
)
from .local_source import _coerce_trade_date_series, _get_local_data_dir, _read_local_daily
from .local_source import _resolve_local_price_path
from .mysql_support import (
    TableNotFoundError,
    _format_sa_error,
    _get_mysql_engine,
    _quote_sql_identifier,
)
from .trade_calendar import _parse_date_yyyymmdd_or_iso


logger = logging.getLogger(__name__)
ConfigLoader = Callable[[], object]

_MYSQL_L2_MODE_OFF = "off"
_MYSQL_L2_MODE_WRITE_THROUGH = "write_through"
_MYSQL_L2_MODE_READ_STALE = "read_stale"
_MYSQL_L2_MODE_ALIASES = {
    "0": _MYSQL_L2_MODE_OFF,
    "false": _MYSQL_L2_MODE_OFF,
    "no": _MYSQL_L2_MODE_OFF,
    "off": _MYSQL_L2_MODE_OFF,
    "none": _MYSQL_L2_MODE_OFF,
    "write": _MYSQL_L2_MODE_WRITE_THROUGH,
    "write_through": _MYSQL_L2_MODE_WRITE_THROUGH,
    "write-through": _MYSQL_L2_MODE_WRITE_THROUGH,
    "read": _MYSQL_L2_MODE_READ_STALE,
    "read_stale": _MYSQL_L2_MODE_READ_STALE,
    "read-stale": _MYSQL_L2_MODE_READ_STALE,
    "allow_stale": _MYSQL_L2_MODE_READ_STALE,
    "allow-stale": _MYSQL_L2_MODE_READ_STALE,
}
_SERIOUS_L2_ERRNOS = {
    errno.EACCES,
    errno.EPERM,
    errno.ENOSPC,
    errno.EROFS,
}
if hasattr(errno, "EIO"):
    _SERIOUS_L2_ERRNOS.add(errno.EIO)


def _resolve_cfg(*, cfg, config_loader: ConfigLoader | None = None):
    if cfg is not None:
        return cfg
    if config_loader is not None:
        return config_loader()
    raise ConfigurationError("data.market_data 需要显式传入 cfg。")


def _normalize_ths_index_code_column(df: pd.DataFrame) -> pd.DataFrame:
    if "ths_index_code" in df.columns:
        return df
    if "ts_code" in df.columns:
        return df.rename(columns={"ts_code": "ths_index_code"})
    if "stock_code" in df.columns:
        return df.rename(columns={"stock_code": "ths_index_code"})
    return df


def _thsindex_member_table_name(ths_index_code: str) -> str:
    return str(ths_index_code or "").strip().lower().replace(".", "_")


def _ths_index_daily_table_candidates(ths_index_code: str) -> list[str]:
    primary_name = str(ths_index_code)
    candidates = [primary_name]
    alt_name = primary_name.replace(".", "_")
    if alt_name != primary_name:
        candidates.append(alt_name)
    return candidates


def _dedupe_requested_columns(raw_cols: list[str]) -> list[str]:
    seen = set()
    wanted_cols: list[str] = []
    for c in raw_cols:
        cl = str(c).lower()
        if cl in seen:
            continue
        seen.add(cl)
        wanted_cols.append(c)
    return wanted_cols


def _ensure_trade_date_requested(raw_cols: list[str]) -> list[str]:
    if any(str(c).lower() == "trade_date" for c in raw_cols):
        return raw_cols
    return ["trade_date", *raw_cols]


_DEFAULT_OHLCV_BASE_COLS = ("trade_date", "stock_code", "open", "high", "low", "close")


def _clean_requested_columns(columns: Optional[list[str]]) -> list[str]:
    raw_cols: list[str] = []
    for c in columns or []:
        if c is None:
            continue
        cs = str(c).strip()
        if cs:
            raw_cols.append(cs)
    return raw_cols


def _normalize_ohlcv_output_column_name(column: str) -> str:
    folded = str(column).strip().lower()
    if folded in {"ts_code", "stock_code"}:
        return "stock_code"
    if folded in {"vol", "volume"}:
        return "volume"
    return str(column).strip()


def _resolve_ohlcv_base_columns(cfg) -> list[str]:
    base_cols = list(_DEFAULT_OHLCV_BASE_COLS)
    raw_fields = tuple(getattr(getattr(cfg, "mysql", None), "daily_fields", ()) or ())
    for raw_col in _clean_requested_columns(list(raw_fields)):
        col = _normalize_ohlcv_output_column_name(raw_col)
        if col:
            base_cols.append(col)
    return _dedupe_requested_columns(base_cols)


def _mysql_daily_db_name(cfg, symbol_type: str) -> str:
    value = str(symbol_type or "stock").strip().lower()
    mysql_cfg = getattr(cfg, "mysql", None)
    if value == "stock":
        return str(getattr(mysql_cfg, "stock_db", "stock_data"))
    if value == "index":
        return str(getattr(mysql_cfg, "index_db", "index_data"))
    if value == "etf":
        return str(getattr(mysql_cfg, "etf_db", "etf_data"))
    raise DataValidationError(f"symbol_type must be stock/index/etf, got {symbol_type!r}")


def _normalize_daily_requested_columns(columns: Optional[list[str]]) -> list[str]:
    if columns is None:
        return []

    raw_cols: list[str] = []
    for cs in _clean_requested_columns(columns):
        if cs.lower() == "stock_code":
            cs = "ts_code"
        raw_cols.append(cs)

    return _dedupe_requested_columns(_ensure_trade_date_requested(raw_cols))


def _normalize_ths_index_requested_columns(
    columns: Optional[list[str]],
    *,
    code_column: str,
) -> list[str]:
    if columns is None:
        return []

    raw_cols: list[str] = []
    for cs in _clean_requested_columns(columns):
        cl = cs.lower()
        if cl in {"index_code", "ths_index_code", "ts_code", "stock_code"}:
            cs = code_column
        elif cl in {"volume", "vol"}:
            cs = "volume"
        raw_cols.append(cs)

    return _dedupe_requested_columns(_ensure_trade_date_requested(raw_cols))


def _build_ths_index_mysql_column_candidates(
    columns: Optional[list[str]],
) -> list[list[str] | None]:
    if columns is None:
        return [None]

    raw_cols = _normalize_ths_index_requested_columns(columns, code_column="ts_code")
    candidates: list[list[str]] = [raw_cols, *_build_ths_index_volume_fallback_candidates(raw_cols)]

    seen_candidates: set[tuple[str, ...]] = set()
    out: list[list[str]] = []
    for cols in candidates:
        deduped_cols = _dedupe_requested_columns(cols)
        key = tuple(str(c).lower() for c in deduped_cols)
        if key in seen_candidates:
            continue
        seen_candidates.add(key)
        out.append(deduped_cols)
    return out


def _build_ths_index_volume_fallback_candidates(raw_cols: list[str]) -> list[list[str]]:
    has_volume = any(str(c).lower() == "volume" for c in raw_cols)
    has_vol = any(str(c).lower() == "vol" for c in raw_cols)

    candidates: list[list[str]] = []
    if has_volume and not has_vol:
        candidates.append(
            ["vol" if str(c).lower() == "volume" else c for c in raw_cols]
        )
    if has_volume:
        candidates.append([c for c in raw_cols if str(c).lower() != "volume"])
    if has_vol:
        candidates.append([c for c in raw_cols if str(c).lower() != "vol"])
    return candidates


def _select_ths_index_columns(df: pd.DataFrame, columns: Optional[list[str]]) -> pd.DataFrame:
    if columns is None:
        return df

    wanted = _normalize_ths_index_requested_columns(columns, code_column="ths_index_code")
    missing = [c for c in wanted if c not in df.columns]
    if missing:
        raise DataValidationError(f"行情缺少列: {missing}")

    return df.loc[:, wanted].copy()


def _finalize_daily_frame(df: pd.DataFrame) -> pd.DataFrame:
    if "ts_code" in df.columns:
        df.rename(columns={"ts_code": "stock_code"}, inplace=True)
    return _promote_volume_alias_column(df)


def _finalize_ths_index_daily_frame(
    df: pd.DataFrame,
    columns: Optional[list[str]],
) -> pd.DataFrame:
    df = _normalize_ths_index_code_column(df)
    df = _promote_volume_alias_column(df)
    return _select_ths_index_columns(df, columns)


def _build_ohlcv_keep_columns(df: pd.DataFrame, base_cols: list[str]) -> list[str]:
    keep_cols = [c for c in base_cols if c in df.columns]
    for name in ("stock_name", "volume", "vol"):
        if name in df.columns and name not in keep_cols:
            keep_cols.append(name)
    return keep_cols


def _require_ohlcv_base_columns(df: pd.DataFrame, base_cols: list[str]) -> None:
    missing = []
    for col in base_cols:
        if col in df.columns:
            continue
        if col == "volume" and "vol" in df.columns:
            continue
        missing.append(col)
    if missing:
        raise DataValidationError(f"行情缺少配置列: {missing}")


def _finalize_ohlcv_frame(df: pd.DataFrame, base_cols: list[str]) -> pd.DataFrame:
    df = _promote_volume_alias_column(df)
    _require_ohlcv_base_columns(df, base_cols)
    df = _drop_incomplete_ohlcv_rows(df)
    return df.loc[:, _build_ohlcv_keep_columns(df, base_cols)]


def _promote_volume_alias_column(df: pd.DataFrame) -> pd.DataFrame:
    if "volume" not in df.columns and "vol" in df.columns:
        df["volume"] = df["vol"]
    return df


def _drop_incomplete_ohlcv_rows(df: pd.DataFrame) -> pd.DataFrame:
    required_cols = [col for col in ("open", "high", "low", "close", "volume") if col in df.columns]
    if not required_cols:
        return df

    out = df.copy()
    invalid_mask = pd.Series(False, index=out.index, dtype=bool)
    for col in required_cols:
        out[col] = pd.to_numeric(out[col], errors="coerce")
        invalid_mask = invalid_mask | out[col].isna()

    if not bool(invalid_mask.any()):
        return out

    out = out.loc[~invalid_mask].copy()
    if out.empty:
        raise DataValidationError(f"行情仅包含不完整 OHLCV 行: required={required_cols}")
    return out.reset_index(drop=True)


def _normalize_mysql_trade_date_frame(df: pd.DataFrame) -> pd.DataFrame:
    trade_date = _coerce_trade_date_series(df["trade_date"])
    df["trade_date"] = trade_date
    if trade_date.isna().any():
        bad = df.loc[trade_date.isna()].head(5).to_dict(orient="records")
        raise DataValidationError(f"MySQL 返回的 trade_date 存在 NaT: 示例={bad}")

    if not trade_date.is_monotonic_increasing:
        df.sort_values(by="trade_date", kind="mergesort", inplace=True)
        df.reset_index(drop=True, inplace=True)
    elif not isinstance(df.index, pd.RangeIndex):
        df.reset_index(drop=True, inplace=True)
    return df


def _build_trade_date_where_clause(
    start_ts: pd.Timestamp | None,
    end_ts: pd.Timestamp | None,
) -> tuple[list[str], dict[str, str]]:
    where: list[str] = []
    params: dict[str, str] = {}
    if start_ts is not None:
        where.append("`trade_date` >= :start_date")
        params["start_date"] = start_ts.strftime("%Y%m%d")
    if end_ts is not None:
        where.append("`trade_date` < :end_excl")
        params["end_excl"] = (end_ts + pd.Timedelta(days=1)).strftime("%Y%m%d")
    return where, params


def _build_trade_date_query_window(
    start_date: Optional[str],
    end_date: Optional[str],
) -> tuple[list[str], dict[str, str]]:
    start_ts = _parse_date_yyyymmdd_or_iso(start_date)
    end_ts = _parse_date_yyyymmdd_or_iso(end_date)
    return _build_trade_date_where_clause(start_ts, end_ts)


def _build_mysql_select_query(
    *,
    table_ident: str,
    cols_sql: str,
    where: list[str],
) -> str:
    query = f"SELECT {cols_sql} FROM {table_ident}"
    if where:
        query += " WHERE " + " AND ".join(where)
    return query


def _normalize_symbol_table_name(symbol_code: str) -> str:
    return str(symbol_code or "").strip().replace(".", "_")


def _build_mysql_coverage_query_context(
    symbol_code: str,
    *,
    where: list[str],
) -> tuple[str, str]:
    table_name = _normalize_symbol_table_name(symbol_code)
    table_ident = _quote_sql_identifier(table_name, kind="table")
    query = _build_mysql_select_query(
        table_ident=table_ident,
        cols_sql="COUNT(*) AS row_count",
        where=where,
    )
    return table_name, query


def _try_read_local_market_daily(
    symbol_code: str,
    *,
    start_date: Optional[str],
    end_date: Optional[str],
    columns: Optional[list[str]],
) -> pd.DataFrame | None:
    local_dir = _get_local_data_dir()
    if local_dir is None:
        return None
    return _read_local_daily(
        local_dir,
        symbol_code,
        start_date=start_date,
        end_date=end_date,
        columns=columns,
    )


def _mysql_l2_mode_from_env() -> str:
    raw = str(os.environ.get("PRICE_L2_MYSQL_MODE") or _MYSQL_L2_MODE_OFF).strip().lower()
    return _MYSQL_L2_MODE_ALIASES.get(raw, _MYSQL_L2_MODE_OFF)


def _safe_l2_path_part(value: object) -> str:
    text = str(value or "").strip()
    if not text:
        return "default"
    return "".join(ch if ch.isalnum() or ch in {"-", "_", "."} else "_" for ch in text)


def _default_mysql_l2_cache_dir(cfg, *, db_name: str) -> Path:
    configured = str(os.environ.get("PRICE_L2_MYSQL_CACHE_DIR") or "").strip()
    if configured:
        return Path(configured).expanduser().resolve()
    base_dir = default_price_l2_cache_dir(cfg).parent
    return base_dir / "mysql_ohlcv" / _safe_l2_path_part(db_name)


def _build_mysql_l2_cache_bundle(
    cfg,
    *,
    db_name: str,
) -> tuple[PriceParquetL2Cache | None, str, bool]:
    mode = _mysql_l2_mode_from_env()
    if mode == _MYSQL_L2_MODE_OFF or not price_l2_cache_enabled_from_env():
        return None, _MYSQL_L2_MODE_OFF, False
    write_l2 = price_l2_cache_write_enabled_from_env(default=True)
    return PriceParquetL2Cache(_default_mysql_l2_cache_dir(cfg, db_name=db_name)), mode, write_l2


def _l2_frame_covers_window(
    df: pd.DataFrame,
    *,
    start_date: Optional[str],
    end_date: Optional[str],
) -> bool:
    if not start_date or not end_date or "trade_date" not in df.columns or df.empty:
        return False
    try:
        trade_dates = _coerce_trade_date_series(df["trade_date"])
        start_ts = _parse_date_yyyymmdd_or_iso(start_date)
        end_ts = _parse_date_yyyymmdd_or_iso(end_date)
    except Exception:
        return False
    if start_ts is None or end_ts is None or trade_dates.isna().any():
        return False
    return bool(trade_dates.min() <= start_ts and trade_dates.max() >= end_ts)


def _build_local_l2_cache_bundle(
    cfg,
    *,
    config_loader: ConfigLoader | None = None,
) -> tuple[PriceParquetL2Cache | None, bool, bool]:
    use_l2 = price_l2_cache_enabled_from_env()
    write_l2 = price_l2_cache_write_enabled_from_env(default=use_l2)
    if not use_l2 and not write_l2:
        return None, False, False
    cfg = _resolve_cfg(cfg=cfg, config_loader=config_loader)
    return PriceParquetL2Cache(default_price_l2_cache_dir(cfg)), use_l2, write_l2


def _is_serious_l2_os_error(exc: BaseException) -> bool:
    if isinstance(exc, PermissionError):
        return True
    return isinstance(exc, OSError) and getattr(exc, "errno", None) in _SERIOUS_L2_ERRNOS


def _handle_l2_read_error(exc: Exception, *, symbol_code: str, operation: str) -> None:
    if _is_serious_l2_os_error(exc):
        logger.error("L2 cache %s failed for %s: %s", operation, symbol_code, exc)
        raise PriceCacheError(f"{operation} L2 缓存读取失败 {symbol_code}: {exc}") from exc
    logger.warning("L2 cache %s failed for %s; falling back: %s", operation, symbol_code, exc)
    logger.debug("L2 cache %s traceback for %s", operation, symbol_code, exc_info=True)


def _handle_l2_write_error(exc: Exception, *, symbol_code: str, operation: str) -> None:
    if _is_serious_l2_os_error(exc):
        logger.error("L2 cache %s write failed for %s; skipped: %s", operation, symbol_code, exc)
    else:
        logger.warning("L2 cache %s write failed for %s; skipped: %s", operation, symbol_code, exc)
    logger.debug("L2 cache %s write traceback for %s", operation, symbol_code, exc_info=True)


def _slice_l2_price_window(
    df: pd.DataFrame,
    *,
    start_date: Optional[str],
    end_date: Optional[str],
) -> pd.DataFrame:
    if "trade_date" not in df.columns:
        raise DataValidationError("Parquet L2 行情缺少 trade_date 列")
    out = df.copy()
    trade_dates = _coerce_trade_date_series(out["trade_date"])
    if trade_dates.isna().any():
        bad = out.loc[trade_dates.isna()].head(5).to_dict(orient="records")
        raise DataValidationError(f"Parquet L2 行情 trade_date 存在 NaT: {bad}")

    start_ts = _parse_date_yyyymmdd_or_iso(start_date)
    end_ts = _parse_date_yyyymmdd_or_iso(end_date)
    if start_ts is not None:
        mask = trade_dates.ge(start_ts)
        if not bool(mask.all()):
            out = out.loc[mask].copy()
            trade_dates = trade_dates.loc[mask]
    if end_ts is not None:
        mask = trade_dates.le(end_ts)
        if not bool(mask.all()):
            out = out.loc[mask].copy()
            trade_dates = trade_dates.loc[mask]
    out["trade_date"] = trade_dates
    if not trade_dates.is_monotonic_increasing:
        out.sort_values(by="trade_date", kind="mergesort", inplace=True)
    return out.reset_index(drop=True)


def _try_read_local_ohlcv_from_l2(
    symbol_code: str,
    *,
    l2_cache: PriceParquetL2Cache | None,
    source_path: Path | None,
    start_date: Optional[str],
    end_date: Optional[str],
    base_cols: list[str],
) -> pd.DataFrame | None:
    if l2_cache is None:
        return None
    try:
        cached = l2_cache.read_if_fresh(symbol_code, source_csv_path=source_path)
    except Exception as exc:
        _handle_l2_read_error(exc, symbol_code=symbol_code, operation="local_ohlcv")
        return None
    if cached is None:
        return None
    try:
        df = _slice_l2_price_window(cached.frame, start_date=start_date, end_date=end_date)
        return _finalize_ohlcv_frame(df, base_cols)
    except Exception as exc:
        _handle_l2_read_error(exc, symbol_code=symbol_code, operation="local_ohlcv_normalize")
        return None


def _write_local_ohlcv_to_l2(
    symbol_code: str,
    *,
    local_dir: Path,
    l2_cache: PriceParquetL2Cache | None,
    source_path: Path | None,
) -> None:
    if l2_cache is None or source_path is None:
        return
    try:
        cache_df = _read_local_daily(
            local_dir,
            symbol_code,
            start_date=None,
            end_date=None,
            columns=None,
        )
        if cache_df.empty:
            return
        if "direction" not in cache_df.columns:
            cache_df["direction"] = ""
        normalized = normalize_price_frame(cache_df, stock_code=symbol_code, source=str(source_path))
        l2_cache.write(symbol_code, normalized, source_csv_path=source_path)
    except Exception as exc:
        _handle_l2_write_error(exc, symbol_code=symbol_code, operation="local_ohlcv")
        return


def _try_read_local_thsindex_daily(
    ths_index_code: str,
    *,
    start_date: Optional[str],
    end_date: Optional[str],
    columns: Optional[list[str]],
) -> pd.DataFrame | None:
    local_df = _try_read_local_market_daily(
        ths_index_code,
        start_date=start_date,
        end_date=end_date,
        columns=None,
    )
    if local_df is None:
        return None
    return _finalize_ths_index_daily_frame(local_df, columns)


def _try_read_local_ohlcv_frame(
    symbol_code: str,
    *,
    start_date: Optional[str],
    end_date: Optional[str],
    base_cols: list[str],
    cfg,
    config_loader: ConfigLoader | None = None,
) -> pd.DataFrame | None:
    local_dir = _get_local_data_dir()
    if local_dir is None:
        return None
    source_path = _resolve_local_price_path(local_dir, symbol_code)
    l2_cache, use_l2, write_l2 = _build_local_l2_cache_bundle(cfg, config_loader=config_loader)
    if use_l2:
        l2_df = _try_read_local_ohlcv_from_l2(
            symbol_code,
            l2_cache=l2_cache,
            source_path=source_path,
            start_date=start_date,
            end_date=end_date,
            base_cols=base_cols,
        )
        if l2_df is not None:
            return l2_df

    local_df = _read_local_daily(
        local_dir,
        symbol_code,
        start_date=start_date,
        end_date=end_date,
        columns=None,
    )
    if local_df is None:
        return None
    if write_l2:
        _write_local_ohlcv_to_l2(
            symbol_code,
            local_dir=local_dir,
            l2_cache=l2_cache,
            source_path=source_path,
        )
    return _finalize_ohlcv_frame(local_df, base_cols)


def _try_read_mysql_ohlcv_from_l2(
    symbol_code: str,
    *,
    l2_cache: PriceParquetL2Cache | None,
    mode: str,
    start_date: Optional[str],
    end_date: Optional[str],
    base_cols: list[str],
) -> pd.DataFrame | None:
    if l2_cache is None or mode != _MYSQL_L2_MODE_READ_STALE:
        return None
    try:
        cached = l2_cache.read_if_fresh(symbol_code, source_csv_path=None)
    except Exception as exc:
        _handle_l2_read_error(exc, symbol_code=symbol_code, operation="mysql_ohlcv")
        return None
    if cached is None or not _l2_frame_covers_window(
        cached.frame,
        start_date=start_date,
        end_date=end_date,
    ):
        return None
    try:
        df = _slice_l2_price_window(cached.frame, start_date=start_date, end_date=end_date)
        return _finalize_ohlcv_frame(df, base_cols)
    except Exception as exc:
        _handle_l2_read_error(exc, symbol_code=symbol_code, operation="mysql_ohlcv_normalize")
        return None


def _write_mysql_ohlcv_to_l2(
    symbol_code: str,
    df: pd.DataFrame,
    *,
    l2_cache: PriceParquetL2Cache | None,
    write_l2: bool,
) -> None:
    if not write_l2 or l2_cache is None or df.empty:
        return
    try:
        cache_df = df.copy()
        if "direction" not in cache_df.columns:
            cache_df["direction"] = ""
        normalized = normalize_price_frame(cache_df, stock_code=symbol_code, source="mysql_ohlcv")
        l2_cache.write(symbol_code, normalized, source_csv_path=None)
    except Exception as exc:
        _handle_l2_write_error(exc, symbol_code=symbol_code, operation="mysql_ohlcv")
        return


def _resolve_mysql_select_columns(
    columns: Optional[list[str]],
) -> tuple[list[str] | None, str]:
    if columns is None:
        return None, "*"
    wanted_cols = _dedupe_requested_columns(columns)
    return wanted_cols, _quoted_column_list_sql(wanted_cols)


def _build_ohlcv_mysql_probe_columns(base_cols: list[str]) -> list[list[str]]:
    candidates: list[list[str]] = []
    seen: set[tuple[str, ...]] = set()
    for name_col in ["stock_name", None]:
        for vol_col in ("volume", "vol"):
            req_cols: list[str] = []
            volume_requested = False
            for base_col in base_cols:
                if str(base_col).lower() in {"volume", "vol"}:
                    if not volume_requested:
                        req_cols.append(vol_col)
                        volume_requested = True
                    continue
                req_cols.append(base_col)
            if name_col and not any(str(c).lower() == "stock_name" for c in req_cols):
                req_cols.append(name_col)
            if not volume_requested:
                req_cols.append(vol_col)
            deduped_cols = _dedupe_requested_columns(req_cols)
            key = tuple(str(c).lower() for c in deduped_cols)
            if key in seen:
                continue
            seen.add(key)
            candidates.append(deduped_cols)
    return candidates


def _quoted_column_list_sql(wanted_cols: list[str]) -> str:
    return ", ".join(_quote_sql_identifier(c, kind="column") for c in wanted_cols)


def _is_mysql_table_missing_error(err_msg: str) -> bool:
    return "doesn't exist" in err_msg or "Unknown table" in err_msg


def _is_mysql_unknown_column_error(err_msg: str) -> bool:
    return "Unknown column" in err_msg or "unknown column" in err_msg


def _is_missing_column_validation_error(exc: Exception) -> bool:
    msg = str(exc)
    return ("查询列不存在" in msg) or ("缺少列" in msg)


def _missing_mysql_engine_message(
    *,
    db_name: str,
    code_label: str,
    code_value: str,
) -> str:
    return f"MySQL engine 为空: db={db_name!r} {code_label}={code_value!r}"


def _require_mysql_engine(
    db_name: str,
    *,
    cfg,
    config_loader: ConfigLoader | None = None,
    code_label: str,
    code_value: str,
):
    engine = (
        _get_mysql_engine(db_name, cfg=cfg)
        if config_loader is None
        else _get_mysql_engine(db_name, cfg=cfg, config_loader=config_loader)
    )
    if engine is None:
        raise DataSourceError(
            _missing_mysql_engine_message(
                db_name=db_name,
                code_label=code_label,
                code_value=code_value,
            )
        )
    return engine


def _build_mysql_read_runtime(
    *,
    cfg,
    config_loader: ConfigLoader | None = None,
    db_name: str,
    code_label: str,
    code_value: str,
    start_date: Optional[str],
    end_date: Optional[str],
):
    engine_kwargs = {
        "cfg": cfg,
        "code_label": code_label,
        "code_value": code_value,
    }
    if config_loader is not None:
        engine_kwargs["config_loader"] = config_loader
    engine = _require_mysql_engine(db_name, **engine_kwargs)
    where, params = _build_trade_date_query_window(start_date, end_date)
    return engine, where, params


def _build_daily_mysql_query_context(
    symbol_code: str,
    *,
    columns: Optional[list[str]],
    where: list[str],
) -> tuple[str, list[str] | None, str]:
    table_name = _normalize_symbol_table_name(symbol_code)
    table_ident = _quote_sql_identifier(table_name, kind="table")

    wanted_cols: list[str] | None = None
    cols_sql = "*"
    if columns is not None:
        wanted_cols, cols_sql = _resolve_mysql_select_columns(
            _normalize_daily_requested_columns(columns)
        )

    query = _build_mysql_select_query(
        table_ident=table_ident,
        cols_sql=cols_sql,
        where=where,
    )
    return table_name, wanted_cols, query


def _empty_mysql_result_message(
    *,
    db_name: str,
    table_name: str,
    code_label: str,
    code_value: str,
    start_date: Optional[str],
    end_date: Optional[str],
) -> str:
    return (
        f"MySQL 查询结果为空: db={db_name!r} table={table_name!r} {code_label}={code_value!r} "
        f"start_date={start_date!r} end_date={end_date!r}"
    )


def _raise_empty_mysql_result(
    *,
    db_name: str,
    table_name: str,
    code_label: str,
    code_value: str,
    start_date: Optional[str],
    end_date: Optional[str],
) -> None:
    raise PriceDataError(
        _empty_mysql_result_message(
            db_name=db_name,
            table_name=table_name,
            code_label=code_label,
            code_value=code_value,
            start_date=start_date,
            end_date=end_date,
        )
    )


def _ensure_nonempty_mysql_result(
    df: pd.DataFrame,
    *,
    db_name: str,
    table_name: str,
    code_label: str,
    code_value: str,
    start_date: Optional[str],
    end_date: Optional[str],
) -> pd.DataFrame:
    if df.empty:
        _raise_empty_mysql_result(
            db_name=db_name,
            table_name=table_name,
            code_label=code_label,
            code_value=code_value,
            start_date=start_date,
            end_date=end_date,
        )
    return df


def _finalize_nonempty_mysql_trade_date_frame(
    df: pd.DataFrame,
    *,
    db_name: str,
    table_name: str,
    code_label: str,
    code_value: str,
    start_date: Optional[str],
    end_date: Optional[str],
) -> pd.DataFrame:
    df = _ensure_nonempty_mysql_result(
        df,
        db_name=db_name,
        table_name=table_name,
        code_label=code_label,
        code_value=code_value,
        start_date=start_date,
        end_date=end_date,
    )
    return _normalize_mysql_trade_date_frame(df)


def _raise_mysql_query_error(
    *,
    exc: Exception,
    db_name: str,
    table_name: str,
    code_label: str,
    code_value: str,
    wanted_cols: list[str] | None,
) -> None:
    err_msg = _format_sa_error(exc)
    if _is_mysql_table_missing_error(err_msg):
        raise FileNotFoundError(
            f"MySQL 表不存在: db={db_name!r} table={table_name!r} {code_label}={code_value!r}"
        ) from exc
    if wanted_cols is not None and _is_mysql_unknown_column_error(err_msg):
        raise DataValidationError(
            f"MySQL 查询列不存在: db={db_name!r} table={table_name!r} wanted_cols={wanted_cols}"
        ) from exc
    raise DataSourceError(
        f"MySQL 查询失败: db={db_name!r} table={table_name!r} {code_label}={code_value!r} err={err_msg}"
    ) from exc


def _read_mysql_query_frame(
    *,
    query: str,
    engine,
    params: dict[str, str] | None,
    db_name: str,
    table_name: str,
    code_label: str,
    code_value: str,
    wanted_cols: list[str] | None,
) -> pd.DataFrame:
    try:
        from sqlalchemy import text
        from sqlalchemy.exc import SQLAlchemyError

        return pd.read_sql(text(query), con=engine, params=params or None)
    except SQLAlchemyError as exc:
        _raise_mysql_query_error(
            exc=exc,
            db_name=db_name,
            table_name=table_name,
            code_label=code_label,
            code_value=code_value,
            wanted_cols=wanted_cols,
        )


def _probe_ths_index_mysql_candidates(
    *,
    engine,
    db_name: str,
    ths_index_code: str,
    table_candidates: list[str],
    col_candidates: list[list[str] | None],
    where: list[str],
    params: dict[str, str],
) -> tuple[pd.DataFrame, str, list[str] | None]:
    last_key_error: KeyError | None = None
    last_col_error: DataValidationError | None = None
    last_table_not_found: FileNotFoundError | None = None

    for table_name in table_candidates:
        table_ident = _quote_sql_identifier(table_name, kind="table", allow_dot=True)
        for raw_cols in col_candidates:
            wanted_cols, cols_sql = _resolve_mysql_select_columns(raw_cols)
            query = _build_mysql_select_query(
                table_ident=table_ident,
                cols_sql=cols_sql,
                where=where,
            )
            try:
                df = _read_mysql_query_frame(
                    query=query,
                    engine=engine,
                    params=params,
                    db_name=db_name,
                    table_name=table_name,
                    code_label="ths_index_code",
                    code_value=ths_index_code,
                    wanted_cols=wanted_cols,
                )
                return df, table_name, raw_cols
            except KeyError as exc:
                last_key_error = exc
                continue
            except DataValidationError as exc:
                if not _is_missing_column_validation_error(exc):
                    raise
                last_col_error = exc
                continue
            except FileNotFoundError as exc:
                last_table_not_found = exc
                break

    if last_key_error is not None:
        raise last_key_error
    if last_col_error is not None:
        raise last_col_error
    if last_table_not_found is not None:
        primary_name = table_candidates[0] if table_candidates else str(ths_index_code)
        alt_table_name = table_candidates[1] if len(table_candidates) > 1 else None
        if alt_table_name and alt_table_name != primary_name:
            raise FileNotFoundError(
                f"MySQL 表不存在: db={db_name!r} table={primary_name!r} or {alt_table_name!r} "
                f"ths_index_code={ths_index_code!r}"
            ) from last_table_not_found
        raise last_table_not_found
    raise DataSourceError(f"MySQL 查询失败: db={db_name!r} ths_index_code={ths_index_code!r} 未知原因")


def _iter_unique_nonempty_symbol_codes(symbol_codes: Iterable[object]) -> Iterable[str]:
    seen: set[str] = set()
    for raw_code in symbol_codes:
        code = str(raw_code or "").strip()
        if not code or code in seen:
            continue
        seen.add(code)
        yield code


def read_daily_from_mysql(
    symbol_code: str,
    symbol_type: str = "stock",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    columns: Optional[list[str]] = None,
    *,
    cfg,
    config_loader: ConfigLoader | None = None,
) -> pd.DataFrame:
    """
    Read daily bars from MySQL/local source for stock/index/ETF symbol.
    """
    local_df = _try_read_local_market_daily(
        symbol_code,
        start_date=start_date,
        end_date=end_date,
        columns=columns,
    )
    if local_df is not None:
        return local_df

    cfg = _resolve_cfg(cfg=cfg, config_loader=config_loader)
    db_name = _mysql_daily_db_name(cfg, symbol_type)

    engine, where, params = _build_mysql_read_runtime(
        cfg=cfg,
        config_loader=config_loader,
        db_name=db_name,
        code_label="symbol_code",
        code_value=symbol_code,
        start_date=start_date,
        end_date=end_date,
    )

    table_name, wanted_cols, query = _build_daily_mysql_query_context(
        symbol_code,
        columns=columns,
        where=where,
    )

    df = _read_mysql_query_frame(
        query=query,
        engine=engine,
        params=params,
        db_name=db_name,
        table_name=table_name,
        code_label="symbol_code",
        code_value=symbol_code,
        wanted_cols=wanted_cols,
    )

    df = _finalize_nonempty_mysql_trade_date_frame(
        df,
        db_name=db_name,
        table_name=table_name,
        code_label="symbol_code",
        code_value=symbol_code,
        start_date=start_date,
        end_date=end_date,
    )
    return _finalize_daily_frame(df)


def read_thsindex_daily_from_mysql(
    ths_index_code: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    columns: Optional[list[str]] = None,
    *,
    cfg,
    config_loader: ConfigLoader | None = None,
) -> pd.DataFrame:
    """
    Read THS index daily bars from MySQL/local source.

    Local CSV fallback stays tolerant of historical column names: `ts_code` and
    `stock_code` are normalized to `ths_index_code`, while `vol` is promoted to
    canonical `volume` output when available and only dropped after all volume
    aliases are exhausted.
    """
    local_df = _try_read_local_thsindex_daily(
        ths_index_code,
        start_date=start_date,
        end_date=end_date,
        columns=columns,
    )
    if local_df is not None:
        return local_df

    table_candidates = _ths_index_daily_table_candidates(ths_index_code)
    cfg = _resolve_cfg(cfg=cfg, config_loader=config_loader)
    db_name = cfg.mysql.ths_index_db

    engine, where, params = _build_mysql_read_runtime(
        cfg=cfg,
        config_loader=config_loader,
        db_name=db_name,
        code_label="ths_index_code",
        code_value=ths_index_code,
        start_date=start_date,
        end_date=end_date,
    )

    col_candidates = _build_ths_index_mysql_column_candidates(columns)

    df, used_table_name, used_columns = _probe_ths_index_mysql_candidates(
        engine=engine,
        db_name=db_name,
        ths_index_code=ths_index_code,
        table_candidates=table_candidates,
        col_candidates=col_candidates,
        where=where,
        params=params,
    )

    df = _finalize_nonempty_mysql_trade_date_frame(
        df,
        db_name=db_name,
        table_name=used_table_name,
        code_label="ths_index_code",
        code_value=ths_index_code,
        start_date=start_date,
        end_date=end_date,
    )

    return _finalize_ths_index_daily_frame(df, used_columns)


def _ensure_thsindex_member_mysql_table_exists(
    *,
    engine,
    db_name: str,
    table_name: str,
    ths_index_code: str,
) -> None:
    with engine.connect() as conn:
        from sqlalchemy import text

        exists = conn.execute(
            text(
                """
                SELECT 1
                FROM information_schema.tables
                WHERE table_schema = :db
                  AND table_name = :tbl
            """
            ),
            {"db": db_name, "tbl": table_name},
        ).fetchone()
        if not exists:
            raise TableNotFoundError(
                f"表不存在: {db_name}.{table_name} (由 {ths_index_code} 映射)"
            )


def read_thsindex_member_from_mysql(
    ths_index_code: str,
    *,
    cfg,
    config_loader: ConfigLoader | None = None,
) -> pd.DataFrame:
    table_name = _thsindex_member_table_name(ths_index_code)
    table_ident = _quote_sql_identifier(table_name, kind="table")

    cfg = _resolve_cfg(cfg=cfg, config_loader=config_loader)
    db_name = cfg.mysql.ths_index_member_db
    engine = _require_mysql_engine(
        db_name,
        cfg=cfg,
        config_loader=config_loader,
        code_label="ths_index_code",
        code_value=ths_index_code,
    )
    _ensure_thsindex_member_mysql_table_exists(
        engine=engine,
        db_name=db_name,
        table_name=table_name,
        ths_index_code=ths_index_code,
    )

    query = f"SELECT * FROM {table_ident}"
    return pd.read_sql(query, con=engine)


def _probe_ohlcv_mysql_candidates(
    *,
    symbol_code: str,
    symbol_type: str,
    start_date: Optional[str],
    end_date: Optional[str],
    base_cols: list[str],
    cfg,
) -> pd.DataFrame:
    last_key_error: KeyError | None = None
    last_col_error: DataValidationError | None = None

    for req_cols in _build_ohlcv_mysql_probe_columns(base_cols):
        try:
            return read_daily_from_mysql(
                symbol_code,
                symbol_type=symbol_type,
                start_date=start_date,
                end_date=end_date,
                columns=req_cols,
                cfg=cfg,
            )
        except KeyError as exc:
            last_key_error = exc
            continue
        except DataValidationError as exc:
            if not _is_missing_column_validation_error(exc):
                raise
            last_col_error = exc
            continue

    if last_key_error is not None:
        raise last_key_error
    if last_col_error is not None:
        raise last_col_error
    raise PriceDataError(f"读取行情失败: symbol_code={symbol_code!r}")


def read_ohlcv_from_mysql(
    symbol_code: str,
    symbol_type: str = "stock",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    *,
    cfg,
    config_loader: ConfigLoader | None = None,
) -> pd.DataFrame:
    """
    Read minimum OHLCV columns required by strategies.

    The reader first prefers `stock_name` plus a canonical `volume` column, but
    it will gracefully fall back across `volume`/`vol` and optional
    `stock_name` availability so older schemas do not break the main strategy
    path.
    """
    cfg = _resolve_cfg(cfg=cfg, config_loader=config_loader)
    base_cols = _resolve_ohlcv_base_columns(cfg)

    local_df = _try_read_local_ohlcv_frame(
        symbol_code,
        start_date=start_date,
        end_date=end_date,
        base_cols=base_cols,
        cfg=cfg,
        config_loader=config_loader,
    )
    if local_df is not None:
        return local_df

    db_name = _mysql_daily_db_name(cfg, symbol_type)
    l2_cache, l2_mode, write_l2 = _build_mysql_l2_cache_bundle(cfg, db_name=db_name)

    l2_df = _try_read_mysql_ohlcv_from_l2(
        symbol_code,
        l2_cache=l2_cache,
        mode=l2_mode,
        start_date=start_date,
        end_date=end_date,
        base_cols=base_cols,
    )
    if l2_df is not None:
        return l2_df

    df = _probe_ohlcv_mysql_candidates(
        symbol_code=symbol_code,
        symbol_type=symbol_type,
        start_date=start_date,
        end_date=end_date,
        base_cols=base_cols,
        cfg=cfg,
    )
    out = _finalize_ohlcv_frame(df, base_cols)
    _write_mysql_ohlcv_to_l2(
        symbol_code,
        out,
        l2_cache=l2_cache,
        write_l2=write_l2,
    )
    return out


def probe_ohlcv_availability(
    symbol_codes: Iterable[str],
    symbol_type: str = "stock",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    *,
    cfg,
    config_loader: ConfigLoader | None = None,
) -> dict[str, bool]:
    """
    Return whether each symbol has at least one price row in the requested window.

    This is a cheap adapter-level probe used before expensive OHLCV reads. It
    intentionally treats missing tables as unavailable while preserving other
    data-source errors as failures.
    """
    symbols = tuple(_iter_unique_nonempty_symbol_codes(symbol_codes))
    if not symbols:
        return {}
    if _get_local_data_dir() is not None:
        return _probe_local_ohlcv_availability(
            symbols,
            start_date=start_date,
            end_date=end_date,
        )

    cfg = _resolve_cfg(cfg=cfg, config_loader=config_loader)
    db_name = _mysql_daily_db_name(cfg, symbol_type)
    engine, where, params = _build_mysql_read_runtime(
        cfg=cfg,
        config_loader=config_loader,
        db_name=db_name,
        code_label="symbol_code",
        code_value=",".join(symbols[:5]),
        start_date=start_date,
        end_date=end_date,
    )
    out: dict[str, bool] = {}
    for symbol in symbols:
        table_name, query = _build_mysql_coverage_query_context(symbol, where=where)
        try:
            df = _read_mysql_query_frame(
                query=query,
                engine=engine,
                params=params,
                db_name=db_name,
                table_name=table_name,
                code_label="symbol_code",
                code_value=symbol,
                wanted_cols=("trade_date",),
            )
        except FileNotFoundError:
            out[symbol] = False
            continue
        if df.empty or "row_count" not in df.columns:
            out[symbol] = False
            continue
        out[symbol] = int(df["row_count"].iloc[0] or 0) > 0
    return out


def _probe_local_ohlcv_availability(
    symbol_codes: tuple[str, ...],
    *,
    start_date: Optional[str],
    end_date: Optional[str],
) -> dict[str, bool]:
    local_dir = _get_local_data_dir()
    if local_dir is None:
        return {symbol: False for symbol in symbol_codes}
    out: dict[str, bool] = {}
    for symbol in symbol_codes:
        try:
            frame = _read_local_daily(
                local_dir,
                symbol,
                start_date=start_date,
                end_date=end_date,
                columns=["trade_date"],
            )
        except (FileNotFoundError, PriceDataError):
            out[symbol] = False
            continue
        out[symbol] = not frame.empty
    return out


def preload_ohlcv_frames(
    symbol_codes: Iterable[str],
    symbol_type: str = "stock",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    *,
    cfg,
    config_loader: ConfigLoader | None = None,
    allow_missing: bool = True,
    progress_desc: str | None = None,
    show_progress: bool = False,
) -> dict[str, pd.DataFrame]:
    """
    Preload OHLCV frames once for a batch session.

    Blank / duplicate codes are ignored after normalization so bulk backtests
    do not pay repeated read costs, and missing symbols are skipped by default
    so the historical per-stock skip behavior stays intact.
    """
    cache: dict[str, pd.DataFrame] = {}
    iterator = _build_preload_ohlcv_iterator(
        symbol_codes,
        progress_desc=progress_desc,
        show_progress=show_progress,
    )
    for code in _iter_unique_nonempty_symbol_codes(iterator):
        frame = _read_preload_ohlcv_frame(
            code,
            symbol_type=symbol_type,
            start_date=start_date,
            end_date=end_date,
            cfg=cfg,
            config_loader=config_loader,
            allow_missing=allow_missing,
        )
        if frame is not None:
            cache[code] = frame
    return cache


def _build_preload_ohlcv_iterator(
    symbol_codes: Iterable[str],
    *,
    progress_desc: str | None,
    show_progress: bool,
):
    if not show_progress:
        return symbol_codes

    from tqdm import tqdm

    return tqdm(
        symbol_codes,
        desc=progress_desc or "Preload",
        unit="stock",
        dynamic_ncols=True,
    )


def _read_preload_ohlcv_frame(
    symbol_code: str,
    *,
    symbol_type: str,
    start_date: Optional[str],
    end_date: Optional[str],
    cfg,
    config_loader: ConfigLoader | None = None,
    allow_missing: bool,
) -> pd.DataFrame | None:
    try:
        return read_ohlcv_from_mysql(
            symbol_code,
            symbol_type=symbol_type,
            start_date=start_date,
            end_date=end_date,
            cfg=cfg,
            config_loader=config_loader,
        )
    except (FileNotFoundError, PriceDataError):
        if not allow_missing:
            raise
        return None


__all__ = [
    "TableNotFoundError",
    "_thsindex_member_table_name",
    "preload_ohlcv_frames",
    "probe_ohlcv_availability",
    "read_daily_from_mysql",
    "read_ohlcv_from_mysql",
    "read_thsindex_daily_from_mysql",
    "read_thsindex_member_from_mysql",
]
