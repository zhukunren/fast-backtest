"""Runtime helpers for explicit strategy and descriptor resolution."""
from __future__ import annotations

from threading import RLock
from typing import cast

from core.exceptions import StrategyError

from .descriptor import LoadedStrategyDescriptor
from .protocol import StrategyLike, TradeFunction


class LoadedStrategyCache:
    """Own parsed strategy descriptors for one runtime scope."""

    def __init__(self) -> None:
        self._cache: dict[str, LoadedStrategyDescriptor] = {}
        self._lock = RLock()

    def clear(self, *, module_name: str | None = None) -> None:
        with self._lock:
            if module_name is None:
                self._cache.clear()
                return
            key = str(module_name or "").strip()
            if key:
                self._cache.pop(key, None)

    def load_descriptor(self, module_name: str) -> LoadedStrategyDescriptor:
        key = str(module_name or "").strip()
        if not key:
            raise StrategyError("strategy module must not be empty")
        with self._lock:
            descriptor = self._cache.get(key)
            if descriptor is None:
                descriptor = _load_descriptor(key)
                self._cache[key] = descriptor
            return descriptor

    def load(self, module_name: str) -> StrategyLike:
        return self.load_descriptor(module_name).strategy


_STRATEGY_CACHE = LoadedStrategyCache()


def create_loaded_strategy_cache() -> LoadedStrategyCache:
    return LoadedStrategyCache()


def clear_loaded_strategy_cache(
    *,
    module_name: str | None = None,
    cache: LoadedStrategyCache | None = None,
) -> None:
    (_STRATEGY_CACHE if cache is None else cache).clear(module_name=module_name)


def strategy_from_trade_func(trade_func: TradeFunction | None) -> StrategyLike | None:
    owner = getattr(trade_func, "__self__", None)
    return cast(StrategyLike | None, owner if owner is not None else None)


def _load_descriptor(module_name: str) -> LoadedStrategyDescriptor:
    from .strategy_loader import load_strategy_descriptor

    return load_strategy_descriptor(module_name)


def load_strategy_descriptor_cached(
    module_name: str,
    *,
    cache: LoadedStrategyCache | None = None,
) -> LoadedStrategyDescriptor:
    return (_STRATEGY_CACHE if cache is None else cache).load_descriptor(module_name)


def load_strategy_cached(
    module_name: str,
    *,
    cache: LoadedStrategyCache | None = None,
) -> StrategyLike:
    return load_strategy_descriptor_cached(module_name, cache=cache).strategy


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
    module_name = str(
        strategy_module_name or getattr(getattr(cfg, "strategy", None), "module", "")
    ).strip()
    return load_strategy_cached(module_name) if module_name else None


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
        raise StrategyError("unable to resolve callable strategy.trade_function")
    return cast(TradeFunction, fn)


__all__ = [
    "LoadedStrategyCache",
    "clear_loaded_strategy_cache",
    "create_loaded_strategy_cache",
    "load_strategy_cached",
    "load_strategy_descriptor_cached",
    "resolve_strategy",
    "resolve_trade_callable",
    "strategy_from_trade_func",
]
