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
from .market_panel import (
    PANEL_SOURCE_AUTO,
    PANEL_SOURCE_OFF,
    PANEL_SOURCE_PARQUET,
    PANEL_SOURCE_SUMMARY_TABLE,
    PanelPreloadResult,
    panel_batch_codes_from_env,
    panel_enabled_from_env,
    panel_path_from_env,
    panel_read_workers_from_env,
    panel_source_from_env,
    preload_panel_ohlcv_frames,
    preload_panel_ohlcv_result,
    read_price_panel,
    read_price_panel_from_parquet,
    read_price_panel_from_summary_table,
    split_panel_by_stock,
    summary_table_from_env,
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
    "PANEL_SOURCE_AUTO",
    "PANEL_SOURCE_OFF",
    "PANEL_SOURCE_PARQUET",
    "PANEL_SOURCE_SUMMARY_TABLE",
    "PanelPreloadResult",
    "compute_trade_date_offset",
    "get_all_stocks",
    "get_trade_calendar",
    "get_trade_days_cached",
    "preload_ohlcv_frames",
    "preload_panel_ohlcv_frames",
    "preload_panel_ohlcv_result",
    "probe_ohlcv_availability",
    "panel_batch_codes_from_env",
    "panel_enabled_from_env",
    "panel_path_from_env",
    "panel_read_workers_from_env",
    "panel_source_from_env",
    "read_price_panel",
    "read_price_panel_from_parquet",
    "read_daily_from_mysql",
    "read_ohlcv_from_mysql",
    "read_price_panel_from_summary_table",
    "read_thsindex_daily_from_mysql",
    "read_thsindex_member_from_mysql",
    "select_time",
    "split_panel_by_stock",
    "summary_table_from_env",
    "_get_mysql_engine",
    "_is_access_denied",
    "_load_mysql_cfg_from_files",
    "_parse_date_yyyymmdd_or_iso",
    "_quote_sql_identifier",
]
