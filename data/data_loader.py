"""Compatibility exports for the historical ``data.data_loader`` module."""
from __future__ import annotations

from typing import Any

from . import __all__ as __all__


def __getattr__(name: str) -> Any:
    if name not in __all__:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    from . import __getattr__ as resolve_data_export

    value = resolve_data_export(name)
    globals()[name] = value
    return value
