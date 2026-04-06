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
    "core.market_timing",
    "core.trade_state_machine",
    "core.strategy_runtime",
)

_RESET_CALLBACKS: dict[str, ResetCallback] = {}
_RESET_LOCK = RLock()
_DEFAULTS_LOADED = False


def _normalize_reset_callback_names(
    names: str | tuple[str, ...] | list[str] | None,
) -> tuple[str, ...]:
    if names is None:
        return ()
    if isinstance(names, str):
        raw_names = (names,)
    else:
        raw_names = tuple(names)
    return tuple(str(name or "").strip() for name in raw_names if str(name or "").strip())


def _list_sorted_reset_callback_names() -> tuple[str, ...]:
    return tuple(sorted(_RESET_CALLBACKS, key=str.casefold))


def _list_sorted_reset_callback_items() -> tuple[tuple[str, ResetCallback], ...]:
    return tuple(sorted(_RESET_CALLBACKS.items(), key=lambda item: item[0].casefold()))


def _resolve_registered_reset_callback_items(
    normalized_names: tuple[str, ...],
) -> tuple[tuple[str, ResetCallback], ...]:
    items: list[tuple[str, ResetCallback]] = []
    for name in normalized_names:
        callback = _RESET_CALLBACKS.get(name)
        if callback is None:
            available = _list_sorted_reset_callback_names()
            raise KeyError(f"reset callback not registered: {name}; available={available}")
        items.append((name, callback))
    return tuple(items)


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


def get_reset_callback(name: str, *, load_defaults: bool = True) -> ResetCallback | None:
    key = str(name or "").strip()
    if not key:
        return None
    if load_defaults:
        _ensure_default_reset_callbacks_loaded()
    with _RESET_LOCK:
        return _RESET_CALLBACKS.get(key)


def list_reset_callbacks(*, load_defaults: bool = True) -> tuple[str, ...]:
    if load_defaults:
        _ensure_default_reset_callbacks_loaded()
    with _RESET_LOCK:
        return _list_sorted_reset_callback_names()


def reset_all(*, load_defaults: bool = True) -> tuple[str, ...]:
    if load_defaults:
        _ensure_default_reset_callbacks_loaded()
    with _RESET_LOCK:
        items = _list_sorted_reset_callback_items()
    for _name, callback in items:
        callback()
    return tuple(name for name, _callback in items)


def run_reset_callbacks(
    names: str | tuple[str, ...] | list[str] | None,
    *,
    load_defaults: bool = True,
) -> tuple[str, ...]:
    normalized = _normalize_reset_callback_names(names)
    if not normalized:
        return ()
    if load_defaults:
        _ensure_default_reset_callbacks_loaded()
    with _RESET_LOCK:
        items = _resolve_registered_reset_callback_items(normalized)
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
    "get_reset_callback",
    "list_reset_callbacks",
    "register_reset_callback",
    "reset_all",
    "run_reset_callbacks",
    "unregister_reset_callback",
]
