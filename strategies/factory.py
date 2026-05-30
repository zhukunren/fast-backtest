"""
Helpers for exporting the class-based strategy runtime contract.
"""
from __future__ import annotations

import sys
from typing import Any, Callable

import pandas as pd

from .base import BaseStrategy

TradeFunction = Callable[[pd.DataFrame], pd.DataFrame]
MarketFeatureFunction = Callable[[pd.DataFrame], pd.DataFrame]
PanelFeatureFunction = Callable[[pd.DataFrame], pd.DataFrame]
PanelSignalFunction = Callable[[pd.DataFrame], pd.DataFrame]
TimingFunction = Callable[..., Any]
ResetFunction = Callable[[], None]


def _clear_module_lru_caches(module_name: str) -> None:
    module = sys.modules.get(str(module_name or "").strip())
    if module is None:
        return
    for attr_name in sorted(vars(module), key=str.casefold):
        cache_clear = getattr(getattr(module, attr_name), "cache_clear", None)
        if callable(cache_clear):
            cache_clear()


def _build_runtime_reset(
    *,
    module_name: str,
    explicit_reset: ResetFunction | None,
) -> ResetFunction:
    def _reset() -> None:
        if callable(explicit_reset):
            explicit_reset()
        _clear_module_lru_caches(module_name)

    return _reset


def create_strategy_class(
    *,
    trade_function: TradeFunction,
    strategy_meta: dict[str, Any],
    build_market_features: MarketFeatureFunction | None = None,
    build_panel_features: PanelFeatureFunction | None = None,
    build_panel_signals: PanelSignalFunction | None = None,
    build_v2_signals: PanelSignalFunction | None = None,
    build_time_ok: TimingFunction | None = None,
    build_board_time_ok: TimingFunction | None = None,
    reset_runtime_state: ResetFunction | None = None,
    class_name: str = "Strategy",
) -> type[BaseStrategy]:
    """
    Build a zero-arg Strategy subclass around module-level strategy functions.

    This keeps the runtime contract class-based while letting template-style
    modules preserve their existing editable function blocks.
    """
    if not callable(trade_function):
        raise TypeError("trade_function must be callable")
    if not isinstance(strategy_meta, dict):
        raise TypeError("strategy_meta must be a dict")

    def _trade(self: BaseStrategy, df: pd.DataFrame) -> pd.DataFrame:
        return trade_function(df)

    runtime_reset = _build_runtime_reset(
        module_name=getattr(trade_function, "__module__", __name__),
        explicit_reset=reset_runtime_state,
    )
    namespace: dict[str, Any] = {
        "__module__": getattr(trade_function, "__module__", __name__),
        "STRATEGY_META": strategy_meta,
        "trade_function": _trade,
        "reset_runtime_state": staticmethod(runtime_reset),
    }
    if callable(build_time_ok):
        namespace["build_time_ok"] = staticmethod(build_time_ok)
    if callable(build_board_time_ok):
        namespace["build_board_time_ok"] = staticmethod(build_board_time_ok)
    if callable(build_market_features):
        namespace["build_market_features"] = staticmethod(build_market_features)
    if callable(build_panel_features):
        namespace["build_panel_features"] = staticmethod(build_panel_features)
    if callable(build_panel_signals):
        namespace["build_panel_signals"] = staticmethod(build_panel_signals)
    if callable(build_v2_signals):
        namespace["build_v2_signals"] = staticmethod(build_v2_signals)
    return type(class_name, (BaseStrategy,), namespace)
