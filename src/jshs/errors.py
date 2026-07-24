"""Public exception types."""

from __future__ import annotations


class BacktestError(Exception):
    """Base class for public package errors."""


class DataError(BacktestError):
    """Raised when input market data violates the public data contract."""


class StrategyError(BacktestError):
    """Raised when a strategy returns invalid signals."""
