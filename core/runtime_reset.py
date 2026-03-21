from __future__ import annotations

from typing import Any


def _reset_strategy_runtime(strategy: object | None) -> None:
    if strategy is None:
        return
    reset_fn = getattr(strategy, "reset_runtime_state", None)
    if callable(reset_fn):
        reset_fn()


def reset_runtime_state(
    *,
    strategy: object | None = None,
    clear_strategy_cache: bool = True,
) -> tuple[str, ...]:
    from backtest.netvalue.positions import reset_net_value_jit_warning
    from backtest.signal.board_cache import clear_board_time_cache
    from core.market_timing import clear_timing_cache
    from core.strategy_runtime import clear_loaded_strategy_cache
    from core.trade_state_machine import reset_state_machine_cache, reset_t1_stats

    actions: list[tuple[str, Any]] = [
        ("backtest.netvalue.positions.reset_net_value_jit_warning", reset_net_value_jit_warning),
        ("backtest.signal.board_cache.clear_board_time_cache", clear_board_time_cache),
        ("core.market_timing.clear_timing_cache", clear_timing_cache),
        ("core.trade_state_machine.reset_state_machine_cache", reset_state_machine_cache),
        ("core.trade_state_machine.reset_t1_stats", reset_t1_stats),
    ]
    if clear_strategy_cache:
        actions.append(("core.strategy_runtime.clear_loaded_strategy_cache", clear_loaded_strategy_cache))

    executed: list[str] = []
    for name, callback in actions:
        callback()
        executed.append(name)

    _reset_strategy_runtime(strategy)
    if strategy is not None:
        executed.append("strategy.reset_runtime_state")
    return tuple(executed)


__all__ = ["reset_runtime_state"]
