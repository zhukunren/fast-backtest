"""Public API for the jshs package."""

from __future__ import annotations

from .backtest import Backtest
from .broker import Broker
from .data import load_prices
from .errors import BacktestError, DataError, StrategyError
from .result import BacktestResult
from .strategy import Strategy

__version__ = "0.1.0a0"

__all__ = [
    "Backtest",
    "BacktestError",
    "BacktestResult",
    "Broker",
    "DataError",
    "Strategy",
    "StrategyError",
    "__version__",
    "load_prices",
]
