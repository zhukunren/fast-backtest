"""
Core package public surface.

Prefer importing concrete submodules directly. This package only keeps a
minimal stable facade for commonly used types/functions.
"""

from __future__ import annotations

import os
from importlib import import_module
from typing import Any

_LAZY_IMPORTS = {
    "BacktestError": (".exceptions", "BacktestError"),
    "ConfigurationError": (".exceptions", "ConfigurationError"),
    "DataValidationError": (".exceptions", "DataValidationError"),
    "PriceDataError": (".exceptions", "PriceDataError"),
    "SignalExtractionError": (".exceptions", "SignalExtractionError"),
    "StrategyError": (".exceptions", "StrategyError"),
    "TradeSegmentError": (".exceptions", "TradeSegmentError"),
    "ValidationError": (".exceptions", "ValidationError"),
    "ExecutionPolicy": (".contracts.execution", "ExecutionPolicy"),
    "get_execution_policy": (".contracts.execution", "get_execution_policy"),
    "UniverseResolution": (".universe", "UniverseResolution"),
    "UniverseSpec": (".universe", "UniverseSpec"),
}


def resolve_worker_count(requested: int | None, *, default: int = 1) -> int:
    """Resolve one bounded worker count for the V1 scheduler."""
    if requested is None:
        resolved_default = int(default)
        if resolved_default <= 0:
            raise ValueError("default worker count must be >= 1")
        return resolved_default
    if int(requested) == -1:
        return max(1, os.cpu_count() or 1)
    resolved = int(requested)
    if resolved == 0 or resolved < -1:
        raise ValueError("worker count must be >= 1 or -1")
    return resolved


def __getattr__(name: str) -> Any:
    target = _LAZY_IMPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr_name = target
    value = getattr(import_module(module_name, __name__), attr_name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))


__all__ = [
    "BacktestError",
    "ConfigurationError",
    "DataValidationError",
    "ExecutionPolicy",
    "PriceDataError",
    "SignalExtractionError",
    "StrategyError",
    "TradeSegmentError",
    "UniverseResolution",
    "UniverseSpec",
    "ValidationError",
    "get_execution_policy",
    "resolve_worker_count",
]
