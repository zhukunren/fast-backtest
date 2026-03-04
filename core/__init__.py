"""
核心模块
"""
from .global_store import (
    clear_memory_outputs, create_store, MemoryStore
)
# 兼容旧代码直接引用 core.global_store
from . import global_store  # noqa: F401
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
from .schema import (
    normalize_signal_frame,
    normalize_signal_frame_strict,
    normalize_trade_output,
    normalize_price_frame,
)
from .execution_policy import ExecutionPolicy, get_execution_policy
from .execution_context import ExecutionContext, get_execution_context
from .invariants import assert_sorted_unique, ensure_trade_date_normalized, assert_positive_float, assert_direction_values
from .constants import (
    DIRECTION_BUY, DIRECTION_SELL, DIRECTION_NONE, VALID_DIRECTIONS,
    COL_TRADE_DATE, COL_STOCK_CODE,
    SIGNAL_COL_BUY_RAW, SIGNAL_COL_SELL_RAW, SIGNAL_COL_BUY, SIGNAL_COL_SELL, SIGNAL_COL_DIRECTION,
    SIGNAL_COLS_RAW, SIGNAL_COLS_PROCESSED, SIGNAL_COLS_ALL,
    OHLCV_COLS, RISK_COL_NEXT_UP_LIMIT_OK,
    LIMIT_UP_PCT_MAIN, LIMIT_UP_PCT_CYTECH, LIMIT_UP_PCT_BEIJING, LIMIT_UP_PCT_ST,
    LIMIT_UP_PERCENT_MAIN, LIMIT_UP_PERCENT_CYTECH, LIMIT_UP_PERCENT_BEIJING, LIMIT_UP_PERCENT_ST,
    DEFAULT_LOT_SIZE, DEFAULT_TRADE_CALENDAR_MISSING_WARN_RATIO, POSITION_UTILIZATION_THRESHOLD,
    STOP_LOSS_THRESHOLD, DEFAULT_WARN_DD, DEFAULT_DANGER_DD, DEFAULT_LOCK_DD, FLOAT_TOLERANCE
)
from .exceptions import (
    BacktestError,
    StrategyError,
    DataValidationError,
    PriceDataError,
    SignalExtractionError,
    TradeSegmentError,
    ConfigurationError,
    ValidationError,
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
    'clear_memory_outputs', 'create_store', 'MemoryStore',
    # strategy_spec
    'get_strategy_spec', 'StrategySpec', 'RiskControlSpec', 'parse_sort_spec', 'write_strategy_spec',
    'set_strategy_module', 'get_strategy_module', 'resolve_trade_function', 'get_strategy_risk_config',
    # run metadata/logging
    'get_run_logger', 'build_run_metadata', 'create_run_id', 'write_run_metadata',
    # schema
    'normalize_signal_frame', 'normalize_signal_frame_strict', 'normalize_trade_output', 'normalize_price_frame',
    # execution policy
    'ExecutionPolicy', 'get_execution_policy', 'ExecutionContext', 'get_execution_context',
    # invariants
    'assert_sorted_unique', 'ensure_trade_date_normalized', 'assert_positive_float', 'assert_direction_values',
    # constants
    'DIRECTION_BUY', 'DIRECTION_SELL', 'DIRECTION_NONE', 'VALID_DIRECTIONS',
    'COL_TRADE_DATE', 'COL_STOCK_CODE',
    'SIGNAL_COL_BUY_RAW', 'SIGNAL_COL_SELL_RAW', 'SIGNAL_COL_BUY', 'SIGNAL_COL_SELL', 'SIGNAL_COL_DIRECTION',
    'SIGNAL_COLS_RAW', 'SIGNAL_COLS_PROCESSED', 'SIGNAL_COLS_ALL',
    'OHLCV_COLS', 'RISK_COL_NEXT_UP_LIMIT_OK',
    'LIMIT_UP_PCT_MAIN', 'LIMIT_UP_PCT_CYTECH', 'LIMIT_UP_PCT_BEIJING', 'LIMIT_UP_PCT_ST',
    'LIMIT_UP_PERCENT_MAIN', 'LIMIT_UP_PERCENT_CYTECH', 'LIMIT_UP_PERCENT_BEIJING', 'LIMIT_UP_PERCENT_ST',
    'DEFAULT_LOT_SIZE', 'DEFAULT_TRADE_CALENDAR_MISSING_WARN_RATIO',
    'POSITION_UTILIZATION_THRESHOLD',
    'STOP_LOSS_THRESHOLD', 'DEFAULT_WARN_DD', 'DEFAULT_DANGER_DD', 'DEFAULT_LOCK_DD', 'FLOAT_TOLERANCE',
    # exceptions
    'BacktestError', 'StrategyError', 'DataValidationError', 'PriceDataError',
    'SignalExtractionError', 'TradeSegmentError', 'ConfigurationError', 'ValidationError',
    # pydantic models
    'SignalRecord', 'PriceRecord', 'TradeRecord', 'StrategySignalOutput',
    'BacktestMetrics', 'RiskControlConfig',
    # pydantic validators
    'maybe_validate_signal_frame', 'maybe_validate_price_frame',
    'maybe_validate_trade_records', 'maybe_validate_metrics',
]
