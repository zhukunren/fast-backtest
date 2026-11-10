"""Parquet L2 cache policy and I/O helpers for market-data readers."""

from __future__ import annotations

import errno
import logging
from functools import partial
from pathlib import Path
from typing import Callable, Optional

import pandas as pd

from core.caching.price_l2 import (
    PriceParquetL2Cache,
    default_price_l2_cache_dir,
    price_l2_cache_enabled_from_env,
    price_l2_cache_write_enabled_from_env,
)
from core.dataframe_schema import normalize_price_frame
from core.exceptions import ConfigurationError, DataValidationError, PriceCacheError

from .incomplete_ohlcv import DEFAULT_INCOMPLETE_OHLCV_POLICY, IncompleteOhlcvDataError
from .local_source import _coerce_trade_date_series, _filter_local_trade_date_window, _read_local_daily
from .market_data_frames import _finalize_ohlcv_frame
from .trade_calendar import _parse_date_yyyymmdd_or_iso

logger = logging.getLogger(__name__)
ConfigLoader = Callable[[], object]

_SERIOUS_L2_ERRNOS = {errno.EACCES, errno.EPERM, errno.ENOSPC, errno.EROFS}
if hasattr(errno, "EIO"):
    _SERIOUS_L2_ERRNOS.add(errno.EIO)


def _build_local_l2_cache_bundle(
    cfg, *, config_loader: ConfigLoader | None = None
) -> tuple[PriceParquetL2Cache | None, bool, bool]:
    use_l2 = price_l2_cache_enabled_from_env()
    write_l2 = price_l2_cache_write_enabled_from_env(default=use_l2)
    if not use_l2 and not write_l2:
        return None, False, False
    if cfg is None:
        if config_loader is None:
            raise ConfigurationError("data.market_data 需要显式传入 cfg。")
        cfg = config_loader()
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


def _slice_l2_price_window(df: pd.DataFrame, *, start_date: Optional[str], end_date: Optional[str]) -> pd.DataFrame:
    if "trade_date" not in df.columns:
        raise DataValidationError("Parquet L2 行情缺少 trade_date 列")
    out = df.copy()
    trade_dates = _coerce_trade_date_series(out["trade_date"])
    if trade_dates.isna().any():
        bad = out.loc[trade_dates.isna()].head(5).to_dict(orient="records")
        raise DataValidationError(f"Parquet L2 行情 trade_date 存在 NaT: {bad}")

    out, trade_dates = _filter_local_trade_date_window(
        out, trade_dates, start_ts=_parse_date_yyyymmdd_or_iso(start_date), end_ts=_parse_date_yyyymmdd_or_iso(end_date)
    )
    out["trade_date"] = trade_dates
    if not trade_dates.is_monotonic_increasing:
        out.sort_values(by="trade_date", kind="mergesort", inplace=True)
    return out.reset_index(drop=True)


def _try_read_ohlcv_from_l2(
    symbol_code: str,
    *,
    l2_cache: PriceParquetL2Cache | None,
    source_path: Path | None,
    start_date: Optional[str],
    end_date: Optional[str],
    base_cols: list[str],
    operation: str,
    incomplete_ohlcv_policy: str = DEFAULT_INCOMPLETE_OHLCV_POLICY,
) -> pd.DataFrame | None:
    if l2_cache is None:
        return None
    try:
        cached = l2_cache.read_if_fresh(symbol_code, source_csv_path=source_path)
    except Exception as exc:
        _handle_l2_read_error(exc, symbol_code=symbol_code, operation=operation)
        return None
    if cached is None:
        return None
    try:
        df = _slice_l2_price_window(cached.frame, start_date=start_date, end_date=end_date)
        return _finalize_ohlcv_frame(df, base_cols, incomplete_ohlcv_policy=incomplete_ohlcv_policy)
    except IncompleteOhlcvDataError:
        raise
    except Exception as exc:
        _handle_l2_read_error(exc, symbol_code=symbol_code, operation=f"{operation}_normalize")
        return None


_try_read_local_ohlcv_from_l2 = partial(_try_read_ohlcv_from_l2, operation="local_ohlcv")


def _write_local_ohlcv_to_l2(
    symbol_code: str, *, local_dir: Path, l2_cache: PriceParquetL2Cache | None, source_path: Path | None
) -> None:
    if l2_cache is None or source_path is None:
        return
    try:
        cache_df = _read_local_daily(local_dir, symbol_code, start_date=None, end_date=None, columns=None)
        if cache_df.empty:
            return
        if "direction" not in cache_df.columns:
            cache_df["direction"] = ""
        normalized = normalize_price_frame(cache_df, stock_code=symbol_code, source=str(source_path))
        l2_cache.write(symbol_code, normalized, source_csv_path=source_path)
    except Exception as exc:
        _handle_l2_write_error(exc, symbol_code=symbol_code, operation="local_ohlcv")


__all__ = ["_build_local_l2_cache_bundle", "_try_read_local_ohlcv_from_l2", "_write_local_ohlcv_to_l2"]
