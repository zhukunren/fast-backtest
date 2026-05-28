"""
运行时数据访问 facade。

本包只保留主回测/因子链所需的数据读取、交易日历与股票池辅助能力。
研究策略、参数搜索脚本与研究辅助模块已迁到 ``research/``。
"""
from .data_loader import (
    read_daily_from_mysql,
    read_ohlcv_from_mysql,
    preload_ohlcv_frames,
    preload_panel_ohlcv_frames,
    preload_panel_ohlcv_result,
    probe_ohlcv_availability,
    PANEL_SOURCE_AUTO,
    PANEL_SOURCE_OFF,
    PANEL_SOURCE_SUMMARY_TABLE,
    PanelPreloadResult,
    panel_batch_codes_from_env,
    panel_enabled_from_env,
    panel_read_workers_from_env,
    panel_source_from_env,
    read_price_panel_from_summary_table,
    split_panel_by_stock,
    summary_table_from_env,
    get_all_stocks,
    select_time,
    get_trade_calendar,
    get_trade_days_cached,
    compute_trade_date_offset,
)

__all__ = [
    'read_daily_from_mysql',
    'read_ohlcv_from_mysql',
    'preload_ohlcv_frames',
    'preload_panel_ohlcv_frames',
    'preload_panel_ohlcv_result',
    'probe_ohlcv_availability',
    'PANEL_SOURCE_AUTO',
    'PANEL_SOURCE_OFF',
    'PANEL_SOURCE_SUMMARY_TABLE',
    'PanelPreloadResult',
    'panel_batch_codes_from_env',
    'panel_enabled_from_env',
    'panel_read_workers_from_env',
    'panel_source_from_env',
    'read_price_panel_from_summary_table',
    'split_panel_by_stock',
    'summary_table_from_env',
    'get_all_stocks',
    'select_time',
    'get_trade_calendar',
    'get_trade_days_cached',
    'compute_trade_date_offset',
]
