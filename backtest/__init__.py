"""Backtest package."""

from importlib import import_module
from typing import Any

from core import _register_moved_modules


def _previous_names() -> dict[str, str]:
    from ._module_moves import MOVED_MODULES

    return MOVED_MODULES


_register_moved_modules(__path__, _previous_names)


def __getattr__(name: str) -> Any:
    if name != "reporting":
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module = import_module(".reporting", __name__)
    globals()[name] = module
    return module


__all__ = ["reporting"]
