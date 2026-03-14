"""
Core package public surface.

Prefer importing concrete submodules directly. This package only keeps a
minimal stable facade for commonly used types/functions.
"""

from .exceptions import (
    BacktestError,
    ConfigurationError,
    DataValidationError,
    PriceDataError,
    SignalExtractionError,
    StrategyError,
    TradeSegmentError,
    ValidationError,
)
from .execution_policy import ExecutionPolicy, get_execution_policy
from .global_store import MemoryStore, clear_memory_outputs, create_store
from .strategy_spec import (
    RiskControlSpec,
    StrategySpec,
    get_strategy_risk_config,
    get_strategy_spec,
)

__all__ = [
    "BacktestError",
    "ConfigurationError",
    "DataValidationError",
    "ExecutionPolicy",
    "MemoryStore",
    "PriceDataError",
    "RiskControlSpec",
    "SignalExtractionError",
    "StrategyError",
    "StrategySpec",
    "TradeSegmentError",
    "ValidationError",
    "clear_memory_outputs",
    "create_store",
    "get_execution_policy",
    "get_strategy_risk_config",
    "get_strategy_spec",
]
