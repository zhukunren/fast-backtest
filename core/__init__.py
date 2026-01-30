"""
核心模块
"""
from .global_store import (
    signal_data_dict, stock_data_dict, trade_data_dict, backtest_summary_df,
    merged_signals_df, signal_input_report_df, signal_daily_summary_df,
    all_trade_dates_df, all_trade_dates_report_df,
    return_date_dict, return_date_with_returns_dict, merged_net_value_df, risk_control_summary_df,
    clear_memory_outputs, get_store, create_store, MemoryStore
)
from .strategy_spec import (
    get_strategy_spec,
    StrategySpec,
    RiskControlSpec,
    parse_sort_spec,
    write_strategy_spec,
    set_strategy_module,
    get_strategy_module,
    resolve_trade_function,
    get_strategy_risk_config,
)
from .run_logger import get_run_logger
from .run_metadata import build_run_metadata, create_run_id, write_run_metadata
from .schema import normalize_signal_frame, normalize_trade_output, normalize_price_frame
from .execution_policy import ExecutionPolicy, get_execution_policy
from .constants import (
    DIRECTION_BUY, DIRECTION_SELL, DIRECTION_NONE, VALID_DIRECTIONS,
    SIGNAL_COL_BUY_RAW, SIGNAL_COL_SELL_RAW, SIGNAL_COL_BUY, SIGNAL_COL_SELL, SIGNAL_COL_DIRECTION,
    SIGNAL_COLS_RAW, SIGNAL_COLS_PROCESSED, SIGNAL_COLS_ALL,
    OHLCV_COLS, RISK_COL_NEXT_UP_LIMIT_OK,
    STOP_LOSS_THRESHOLD, DEFAULT_WARN_DD, DEFAULT_DANGER_DD, DEFAULT_LOCK_DD
)
from .exceptions import (
    BacktestError, StrategyError, DataError, ConfigError, EngineError,
    SignalError, TradeError, MetricsError,
    DataFormatError, StrategyLoadError, StrategyExecutionError, ValidationError
)
from .models import (
    SignalRecord, PriceRecord, TradeRecord, StrategySignalOutput,
    BacktestMetrics, RiskControlConfig
)
from .validation import (
    maybe_validate_signal_frame,
    maybe_validate_price_frame,
    maybe_validate_trade_records,
    maybe_validate_metrics,
)

__all__ = [
    # global_store
    'signal_data_dict', 'stock_data_dict', 'trade_data_dict', 'backtest_summary_df',
    'merged_signals_df', 'signal_input_report_df', 'signal_daily_summary_df',
    'all_trade_dates_df', 'all_trade_dates_report_df',
    'return_date_dict', 'return_date_with_returns_dict', 'merged_net_value_df',
    'risk_control_summary_df',
    'clear_memory_outputs', 'get_store', 'create_store', 'MemoryStore',
    # strategy_spec
    'get_strategy_spec', 'StrategySpec', 'RiskControlSpec', 'parse_sort_spec', 'write_strategy_spec',
    'set_strategy_module', 'get_strategy_module', 'resolve_trade_function', 'get_strategy_risk_config',
    # run metadata/logging
    'get_run_logger', 'build_run_metadata', 'create_run_id', 'write_run_metadata',
    # schema
    'normalize_signal_frame', 'normalize_trade_output', 'normalize_price_frame',
    # execution policy
    'ExecutionPolicy', 'get_execution_policy',
    # constants
    'DIRECTION_BUY', 'DIRECTION_SELL', 'DIRECTION_NONE', 'VALID_DIRECTIONS',
    'SIGNAL_COL_BUY_RAW', 'SIGNAL_COL_SELL_RAW', 'SIGNAL_COL_BUY', 'SIGNAL_COL_SELL', 'SIGNAL_COL_DIRECTION',
    'SIGNAL_COLS_RAW', 'SIGNAL_COLS_PROCESSED', 'SIGNAL_COLS_ALL',
    'OHLCV_COLS', 'RISK_COL_NEXT_UP_LIMIT_OK',
    'STOP_LOSS_THRESHOLD', 'DEFAULT_WARN_DD', 'DEFAULT_DANGER_DD', 'DEFAULT_LOCK_DD',
    # exceptions
    'BacktestError', 'StrategyError', 'DataError', 'ConfigError', 'EngineError',
    'SignalError', 'TradeError', 'MetricsError',
    'DataFormatError', 'StrategyLoadError', 'StrategyExecutionError', 'ValidationError',
    # pydantic models
    'SignalRecord', 'PriceRecord', 'TradeRecord', 'StrategySignalOutput',
    'BacktestMetrics', 'RiskControlConfig',
    # pydantic validators
    'maybe_validate_signal_frame', 'maybe_validate_price_frame',
    'maybe_validate_trade_records', 'maybe_validate_metrics',
]
