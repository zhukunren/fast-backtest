"""
Central registry for run-scoped global reset callbacks.
"""
from __future__ import annotations

import importlib
from collections.abc import Callable
from threading import RLock

ResetCallback = Callable[[], None]

_DEFAULT_RESET_MODULES: tuple[str, ...] = (
    "backtest.netvalue.positions",
    "backtest.signal.board_cache",
    "core.trade_state_machine",
    "core.strategy_runtime",
    "strategies.strategy_utils",
)

_RESET_CALLBACKS: dict[str, ResetCallback] = {}
_RESET_LOCK = RLock()
_DEFAULTS_LOADED = False


def register_reset_callback(name: str, callback: ResetCallback) -> None:
    key = str(name or "").strip()
    if not key:
        raise ValueError("reset callback name 不能为空。")
    if not callable(callback):
        raise TypeError(f"reset callback must be callable: {key}")
    with _RESET_LOCK:
        _RESET_CALLBACKS[key] = callback


def unregister_reset_callback(name: str) -> None:
    key = str(name or "").strip()
    if not key:
        return
    with _RESET_LOCK:
        _RESET_CALLBACKS.pop(key, None)


def list_reset_callbacks(*, load_defaults: bool = True) -> tuple[str, ...]:
    if load_defaults:
        _ensure_default_reset_callbacks_loaded()
    with _RESET_LOCK:
        return tuple(sorted(_RESET_CALLBACKS, key=str.casefold))


def reset_all(*, load_defaults: bool = True) -> tuple[str, ...]:
    if load_defaults:
        _ensure_default_reset_callbacks_loaded()
    with _RESET_LOCK:
        items = tuple(sorted(_RESET_CALLBACKS.items(), key=lambda item: item[0].casefold()))
    for _name, callback in items:
        callback()
    return tuple(name for name, _callback in items)


def _ensure_default_reset_callbacks_loaded() -> None:
    global _DEFAULTS_LOADED
    if _DEFAULTS_LOADED:
        return
    with _RESET_LOCK:
        if _DEFAULTS_LOADED:
            return
        for module_name in _DEFAULT_RESET_MODULES:
            importlib.import_module(module_name)
        _DEFAULTS_LOADED = True


__all__ = [
    "list_reset_callbacks",
    "register_reset_callback",
    "reset_all",
    "unregister_reset_callback",
]
