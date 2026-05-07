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
    "backtest.portfolio_runner",
    "backtest.signal.board_cache",
    "core.dataframe_schema",
    "core.market_timing",
    "core.trade_state_machine",
    "core.strategy_runtime",
    "core.validation",
    "data.mysql_support",
    "data.trade_calendar",
)


class ResetRegistry:
    """Own reset callbacks and default-callback loading state."""

    def __init__(self, *, default_modules: tuple[str, ...] = _DEFAULT_RESET_MODULES) -> None:
        self._callbacks: dict[str, ResetCallback] = {}
        self._default_callbacks: dict[str, ResetCallback] = {}
        self._lock = RLock()
        self._defaults_loaded = False
        self._default_modules = default_modules

    def register(self, name: str, callback: ResetCallback, *, default: bool = False) -> None:
        key = str(name or "").strip()
        if not key:
            raise ValueError("reset callback name 不能为空。")
        if not callable(callback):
            raise TypeError(f"reset callback must be callable: {key}")
        with self._lock:
            self._callbacks[key] = callback
            if default:
                self._default_callbacks[key] = callback

    def unregister(self, name: str) -> None:
        key = str(name or "").strip()
        if not key:
            return
        with self._lock:
            self._callbacks.pop(key, None)

    def list_names(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(sorted(self._callbacks, key=str.casefold))

    def list_items(self) -> tuple[tuple[str, ResetCallback], ...]:
        with self._lock:
            return tuple(sorted(self._callbacks.items(), key=lambda item: item[0].casefold()))

    def resolve_items(self, normalized_names: tuple[str, ...]) -> tuple[tuple[str, ResetCallback], ...]:
        with self._lock:
            items: list[tuple[str, ResetCallback]] = []
            for name in normalized_names:
                callback = self._callbacks.get(name)
                if callback is None:
                    available = tuple(sorted(self._callbacks, key=str.casefold))
                    raise KeyError(f"reset callback not registered: {name}; available={available}")
                items.append((name, callback))
            return tuple(items)

    def get(self, name: str) -> ResetCallback | None:
        key = str(name or "").strip()
        if not key:
            return None
        with self._lock:
            return self._callbacks.get(key)

    def clear_custom(self) -> tuple[str, ...]:
        with self._lock:
            default_names = set(self._default_callbacks)
            removed = tuple(
                sorted(
                    (name for name in self._callbacks if name not in default_names),
                    key=str.casefold,
                )
            )
            for name in removed:
                self._callbacks.pop(name, None)
            for name, callback in self._default_callbacks.items():
                self._callbacks[name] = callback
        return removed

    def ensure_defaults_loaded(self) -> None:
        if self._defaults_loaded:
            return
        with self._lock:
            if self._defaults_loaded:
                return
            for module_name in self._default_modules:
                importlib.import_module(module_name)
            self._defaults_loaded = True


_RESET_REGISTRY = ResetRegistry()


def create_reset_registry(*, default_modules: tuple[str, ...] = ()) -> ResetRegistry:
    """Create an isolated reset registry for tests or explicit embedding."""
    return ResetRegistry(default_modules=default_modules)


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
    return _RESET_REGISTRY.list_names()


def _list_sorted_reset_callback_items() -> tuple[tuple[str, ResetCallback], ...]:
    return _RESET_REGISTRY.list_items()


def _resolve_registered_reset_callback_items(
    normalized_names: tuple[str, ...],
) -> tuple[tuple[str, ResetCallback], ...]:
    return _RESET_REGISTRY.resolve_items(normalized_names)


def register_reset_callback(
    name: str,
    callback: ResetCallback,
    *,
    default: bool = False,
    registry: ResetRegistry | None = None,
) -> None:
    target = _RESET_REGISTRY if registry is None else registry
    target.register(name, callback, default=default)


def unregister_reset_callback(name: str, *, registry: ResetRegistry | None = None) -> None:
    target = _RESET_REGISTRY if registry is None else registry
    target.unregister(name)


def clear_custom_reset_callbacks(
    *,
    load_defaults: bool = True,
    registry: ResetRegistry | None = None,
) -> tuple[str, ...]:
    """
    Remove non-default reset callbacks while keeping the built-in runtime reset surface.

    This is intended for tests and explicit lifecycle boundaries that register
    temporary callbacks. Built-in callbacks are registered with ``default=True``
    so this function can also restore them if a test temporarily overwrote a
    default callback name.
    """
    target = _RESET_REGISTRY if registry is None else registry
    if load_defaults:
        _ensure_default_reset_callbacks_loaded(registry=target)
    return target.clear_custom()


def get_reset_callback(
    name: str,
    *,
    load_defaults: bool = True,
    registry: ResetRegistry | None = None,
) -> ResetCallback | None:
    target = _RESET_REGISTRY if registry is None else registry
    if load_defaults:
        _ensure_default_reset_callbacks_loaded(registry=target)
    return target.get(name)


def list_reset_callbacks(
    *,
    load_defaults: bool = True,
    registry: ResetRegistry | None = None,
) -> tuple[str, ...]:
    target = _RESET_REGISTRY if registry is None else registry
    if load_defaults:
        _ensure_default_reset_callbacks_loaded(registry=target)
    return target.list_names()


def reset_all(
    *,
    load_defaults: bool = True,
    registry: ResetRegistry | None = None,
) -> tuple[str, ...]:
    target = _RESET_REGISTRY if registry is None else registry
    if load_defaults:
        _ensure_default_reset_callbacks_loaded(registry=target)
    items = target.list_items()
    for _name, callback in items:
        callback()
    return tuple(name for name, _callback in items)


def run_reset_callbacks(
    names: str | tuple[str, ...] | list[str] | None,
    *,
    load_defaults: bool = True,
    registry: ResetRegistry | None = None,
) -> tuple[str, ...]:
    target = _RESET_REGISTRY if registry is None else registry
    normalized = _normalize_reset_callback_names(names)
    if not normalized:
        return ()
    if load_defaults:
        _ensure_default_reset_callbacks_loaded(registry=target)
    items = target.resolve_items(normalized)
    for _name, callback in items:
        callback()
    return tuple(name for name, _callback in items)


def _ensure_default_reset_callbacks_loaded(*, registry: ResetRegistry | None = None) -> None:
    target = _RESET_REGISTRY if registry is None else registry
    target.ensure_defaults_loaded()


__all__ = [
    "ResetRegistry",
    "clear_custom_reset_callbacks",
    "create_reset_registry",
    "get_reset_callback",
    "list_reset_callbacks",
    "register_reset_callback",
    "reset_all",
    "run_reset_callbacks",
    "unregister_reset_callback",
]
