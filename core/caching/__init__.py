"""Caching package for explicit run-scoped and local price caches."""

from __future__ import annotations

from importlib import import_module
from typing import Any

_EXPORTS = {
    "CachedSignalBatch",
    "ExecutionCache",
    "FeatureCacheKey",
    "NodeCacheKey",
    "PanelSnapshotKey",
    "SignalCacheKey",
    "parameter_digest",
}


def __getattr__(name: str) -> Any:
    if name not in _EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(".plan_cache", __name__), name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | _EXPORTS, key=str.casefold)


__all__ = [
    "CachedSignalBatch",
    "ExecutionCache",
    "FeatureCacheKey",
    "NodeCacheKey",
    "PanelSnapshotKey",
    "SignalCacheKey",
    "parameter_digest",
]
