"""
Helpers for exporting the class-based strategy runtime contract.
"""
from __future__ import annotations

import sys
from collections.abc import Callable
from typing import Any

from .protocol import (
    BoardTimingFunction,
    IndexTimingFunction,
    PanelFeatureFunction,
    PanelSignalFunction,
    ResetFunction,
    SingleSignalFunction,
    TargetWeightFunction,
)

from .base import BaseStrategy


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
    strategy_meta: dict[str, Any],
    strategy_semantics: dict[str, Any] | None = None,
    strategy_description: dict[str, Any] | None = None,
    strategy_limits: dict[str, Any] | None = None,
    build_panel_features: PanelFeatureFunction | None = None,
    build_panel_signals: PanelSignalFunction | None = None,
    build_single_signals: SingleSignalFunction | None = None,
    build_target_weights: TargetWeightFunction | None = None,
    build_time_ok: IndexTimingFunction | None = None,
    build_board_time_ok: BoardTimingFunction | None = None,
    reset_runtime_state: ResetFunction | None = None,
    trade_function: Callable[[Any], Any] | None = None,
    build_market_features: Callable[[Any], Any] | None = None,
    class_name: str = "Strategy",
) -> type[BaseStrategy]:
    """
    Build a zero-arg Strategy subclass around module-level strategy functions.

    This keeps the runtime contract class-based while letting template-style
    modules preserve their existing editable function blocks.
    """
    if not isinstance(strategy_meta, dict):
        raise TypeError("strategy_meta must be a dict")
    if strategy_semantics is not None and not isinstance(strategy_semantics, dict):
        raise TypeError("strategy_semantics must be a dict")
    if strategy_description is not None and not isinstance(strategy_description, dict):
        raise TypeError("strategy_description must be a dict")
    if strategy_limits is not None and not isinstance(strategy_limits, dict):
        raise TypeError("strategy_limits must be a dict")
    if trade_function is not None and not callable(trade_function):
        raise TypeError("trade_function must be callable")
    if build_market_features is not None and not callable(build_market_features):
        raise TypeError("build_market_features must be callable")

    hook_candidates = (
        trade_function,
        build_market_features,
        build_panel_features,
        build_panel_signals,
        build_single_signals,
        build_target_weights,
        build_time_ok,
        build_board_time_ok,
    )
    module_name = next(
        (
            str(getattr(hook, "__module__", "") or "").strip()
            for hook in hook_candidates
            if callable(hook)
        ),
        __name__,
    )

    runtime_reset = _build_runtime_reset(
        module_name=module_name,
        explicit_reset=reset_runtime_state,
    )
    namespace: dict[str, Any] = {
        "__module__": module_name,
        "STRATEGY_META": strategy_meta,
        "STRATEGY_SEMANTICS": dict(strategy_semantics or {}),
        "STRATEGY_DESCRIPTION": dict(strategy_description or {}),
        "STRATEGY_LIMITS": dict(strategy_limits or {}),
        "reset_runtime_state": staticmethod(runtime_reset),
    }
    if callable(trade_function):
        def _trade(self: BaseStrategy, df: Any) -> Any:
            return trade_function(df)

        namespace["trade_function"] = _trade
    if callable(build_market_features):
        namespace["build_market_features"] = staticmethod(build_market_features)
    if callable(build_time_ok):
        namespace["build_time_ok"] = staticmethod(build_time_ok)
    if callable(build_board_time_ok):
        namespace["build_board_time_ok"] = staticmethod(build_board_time_ok)
    if callable(build_panel_features):
        namespace["build_panel_features"] = staticmethod(build_panel_features)
    if callable(build_panel_signals):
        namespace["build_panel_signals"] = staticmethod(build_panel_signals)
    if callable(build_single_signals):
        namespace["build_single_signals"] = staticmethod(build_single_signals)
    if callable(build_target_weights):
        namespace["build_target_weights"] = staticmethod(build_target_weights)
    return type(class_name, (BaseStrategy,), namespace)
