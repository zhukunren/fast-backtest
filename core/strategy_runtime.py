"""
Runtime helpers for explicit strategy resolution.
"""
from __future__ import annotations

import importlib
from threading import RLock
from typing import Any, cast

from core.exceptions import StrategyError
from core.strategy_protocol import StrategyLike, TradeFunction
from runtime_lifecycle.process_reset import register_reset_callback

class LoadedStrategyCache:
    """Own cached strategy instances for one runtime scope."""

    def __init__(self) -> None:
        self._cache: dict[str, StrategyLike] = {}
        self._lock = RLock()

    def clear(self, *, module_name: str | None = None) -> None:
        with self._lock:
            if module_name is None:
                self._cache.clear()
                return
            key = str(module_name or "").strip()
            if key:
                self._cache.pop(key, None)

    def load(self, module_name: str) -> StrategyLike:
        key = str(module_name or "").strip()
        if not key:
            raise StrategyError("strategy module 不能为空。")
        with self._lock:
            strategy = self._cache.get(key)
            if strategy is None:
                strategy = _load_strategy_via_loader(key)
                self._cache[key] = strategy
            return strategy


_STRATEGY_CACHE = LoadedStrategyCache()


def create_loaded_strategy_cache() -> LoadedStrategyCache:
    """Create an isolated loaded-strategy cache for tests or worker embedding."""
    return LoadedStrategyCache()


def clear_loaded_strategy_cache(
    *,
    module_name: str | None = None,
    cache: LoadedStrategyCache | None = None,
) -> None:
    """Clear cached loaded strategy instances used by worker processes."""
    target = _STRATEGY_CACHE if cache is None else cache
    target.clear(module_name=module_name)


register_reset_callback(
    "core.strategy_runtime.clear_loaded_strategy_cache",
    clear_loaded_strategy_cache,
    default=True,
)


def strategy_from_trade_func(trade_func: TradeFunction | None) -> StrategyLike | None:
    owner = getattr(trade_func, "__self__", None)
    return cast(StrategyLike | None, owner if owner is not None else None)


def _load_strategy_via_loader(module_name: str) -> StrategyLike:
    loader_module = importlib.import_module("strategies.strategy_loader")
    loader = getattr(loader_module, "load_strategy", None)
    if not callable(loader):
        raise StrategyError("strategies.strategy_loader.load_strategy 不可用。")
    return cast(StrategyLike, loader(module_name))


def load_strategy_cached(module_name: str, *, cache: LoadedStrategyCache | None = None) -> StrategyLike:
    target = _STRATEGY_CACHE if cache is None else cache
    return target.load(module_name)


def resolve_strategy(
    *,
    strategy: StrategyLike | None = None,
    trade_func: TradeFunction | None = None,
    strategy_module_name: str | None = None,
    cfg=None,
) -> StrategyLike | None:
    if strategy is not None:
        return strategy

    inferred = strategy_from_trade_func(trade_func)
    if inferred is not None:
        return inferred

    module_name = str(strategy_module_name or getattr(getattr(cfg, "strategy", None), "module", "")).strip()
    if module_name:
        return load_strategy_cached(module_name)

    return None


def resolve_trade_callable(
    *,
    trade_func: TradeFunction | None = None,
    strategy: StrategyLike | None = None,
    strategy_module_name: str | None = None,
    cfg=None,
) -> TradeFunction:
    if callable(trade_func):
        return trade_func

    strategy_obj = resolve_strategy(
        strategy=strategy,
        trade_func=trade_func,
        strategy_module_name=strategy_module_name,
        cfg=cfg,
    )
    fn = getattr(strategy_obj, "trade_function", None)
    if not callable(fn):
        raise StrategyError("无法解析可调用的 strategy.trade_function。")
    return fn


__all__ = [
    "LoadedStrategyCache",
    "clear_loaded_strategy_cache",
    "create_loaded_strategy_cache",
    "load_strategy_cached",
    "resolve_strategy",
    "resolve_trade_callable",
    "strategy_from_trade_func",
]
