from __future__ import annotations

from core.reset_registry import run_reset_callbacks


_RUNTIME_RESET_CALLBACK_NAMES: tuple[str, ...] = (
    "backtest.netvalue.positions.reset_net_value_jit_warning",
    "backtest.portfolio_runner.dep_caches",
    "backtest.signal.board_cache.clear_board_time_cache",
    "core.dataframe_schema.clear_dataframe_schema_cache",
    "core.market_timing.clear_board_member_cache",
    "core.market_timing.clear_timing_cache",
    "core.trade_state_machine.reset_state_machine_cache",
    "core.trade_state_machine.reset_t1_stats",
    "core.validation.clear_validation_cache",
    "data.mysql_support.clear_mysql_engine_cache",
    "data.trade_calendar.clear_trade_calendar_cache",
)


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
    """
    Reset run-scoped process globals between tests, batches, or worker runs.

    ``clear_strategy_cache`` only controls the loaded strategy-module cache.
    Timing, board, state-machine, and JIT warning caches are always cleared so
    callers can opt out of strategy re-imports without keeping other runtime
    globals alive across runs.
    """
    callback_names = list(_RUNTIME_RESET_CALLBACK_NAMES)
    if clear_strategy_cache:
        callback_names.append("core.strategy_runtime.clear_loaded_strategy_cache")

    executed = list(run_reset_callbacks(callback_names))

    _reset_strategy_runtime(strategy)
    if strategy is not None:
        executed.append("strategy.reset_runtime_state")
    return tuple(executed)


__all__ = ["reset_runtime_state"]
