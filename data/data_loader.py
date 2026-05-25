"""
Data loader façade module.

This module preserves the historical import surface while delegating
implementation to focused submodules.
"""
from __future__ import annotations

from .market_data import (
    TableNotFoundError,
    preload_ohlcv_frames,
    probe_ohlcv_availability,
    read_daily_from_mysql,
    read_ohlcv_from_mysql,
    read_thsindex_daily_from_mysql,
    read_thsindex_member_from_mysql,
)
from .mysql_support import (
    _get_mysql_engine,
    _is_access_denied,
    _load_mysql_cfg_from_files,
    _quote_sql_identifier,
)
from .trade_calendar import (
    _parse_date_yyyymmdd_or_iso,
    compute_trade_date_offset,
    get_trade_calendar,
    get_trade_days_cached,
)
from .universe_utils import get_all_stocks, select_time

__all__ = [
    "TableNotFoundError",
    "compute_trade_date_offset",
    "get_all_stocks",
    "get_trade_calendar",
    "get_trade_days_cached",
    "preload_ohlcv_frames",
    "probe_ohlcv_availability",
    "read_daily_from_mysql",
    "read_ohlcv_from_mysql",
    "read_thsindex_daily_from_mysql",
    "read_thsindex_member_from_mysql",
    "select_time",
    "_get_mysql_engine",
    "_is_access_denied",
    "_load_mysql_cfg_from_files",
    "_parse_date_yyyymmdd_or_iso",
    "_quote_sql_identifier",
]
