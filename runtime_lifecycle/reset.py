from __future__ import annotations

import logging
from collections.abc import Callable

ResetCallback = Callable[[], object]


def reset_runtime_resources(
    *,
    execution_cache: object | None = None,
    plan_cache: object | None = None,
    leases: tuple[object, ...] = (),
    raise_on_error: bool = True,
) -> tuple[str, ...]:
    """Release resources owned by one resident runtime host.

    This surface deliberately does not touch process-owned database pools or
    the strategy-module cache.  It is used by ``RuntimeHost`` on failure and
    shutdown so a request cannot leave a mapped panel, pure-result cache, or
    compiled-plan cache alive after its owner has gone away. Every cleanup
    step is attempted before errors are raised; duplicate leases close once.
    A host can log errors instead and use successful-operation names to
    retain failed cache ownership.
    """

    resources: list[tuple[str, object | None, str]] = [
        ("execution_cache.clear", execution_cache, "clear"),
        ("plan_cache.clear", plan_cache, "clear"),
    ]
    seen_leases: set[int] = set()
    for lease in leases:
        if id(lease) not in seen_leases:
            resources.append((f"lease.close:{type(lease).__name__}", lease, "close"))
            seen_leases.add(id(lease))

    executed: list[str] = []
    errors: list[Exception] = []
    for name, resource, method in resources:
        try:
            callback = getattr(resource, method, None)
            if callable(callback):
                callback()
                executed.append(name)
        except Exception as exc:
            exc.add_note(f"runtime resource cleanup: {name}")
            errors.append(exc)
            if not raise_on_error:
                try:
                    logging.getLogger(__name__).warning(
                        "runtime_resource_cleanup_failed resource=%s", name, exc_info=True
                    )
                except Exception as report_error:
                    exc.add_note(f"runtime cleanup logging failed: {report_error}")
    if errors and raise_on_error:
        if len(errors) == 1:
            raise errors[0]
        raise ExceptionGroup("runtime resource cleanup failed", errors)
    return tuple(executed)


def _runtime_reset_callbacks(*, clear_strategy_cache: bool) -> tuple[tuple[str, ResetCallback], ...]:
    """Resolve the explicit reset surface only when a reset is requested."""
    from backtest.netvalue.positions import reset_net_value_jit_warning
    from backtest.trade_state_machine import reset_state_machine_cache, reset_t1_stats
    from core.dataframe_schema import clear_dataframe_schema_cache
    from core.validation import clear_validation_cache
    from data.trade_calendar import clear_trade_calendar_cache

    callbacks: list[tuple[str, ResetCallback]] = [
        ("backtest.netvalue.positions.reset_net_value_jit_warning", reset_net_value_jit_warning),
        ("core.dataframe_schema.clear_dataframe_schema_cache", clear_dataframe_schema_cache),
        ("backtest.trade_state_machine.reset_state_machine_cache", reset_state_machine_cache),
        ("backtest.trade_state_machine.reset_t1_stats", reset_t1_stats),
        ("core.validation.clear_validation_cache", clear_validation_cache),
        ("data.trade_calendar.clear_trade_calendar_cache", clear_trade_calendar_cache),
    ]
    if clear_strategy_cache:
        from strategies.runtime_resolver import clear_loaded_strategy_cache

        callbacks.append(("strategies.runtime_resolver.clear_loaded_strategy_cache", clear_loaded_strategy_cache))
    return tuple(callbacks)


def _reset_strategy_runtime(strategy: object | None) -> None:
    if strategy is None:
        return
    reset_fn = getattr(strategy, "reset_runtime_state", None)
    if callable(reset_fn):
        reset_fn()


def reset_runtime_state(*, strategy: object | None = None, clear_strategy_cache: bool = True) -> tuple[str, ...]:
    """
    Reset run-scoped process globals between tests, batches, or worker runs.

    ``clear_strategy_cache`` only controls the loaded strategy-module cache.
    Timing, board, state-machine, and JIT warning caches are always cleared so
    callers can opt out of strategy re-imports without keeping other run-owned
    globals alive across runs. Process-owned resources such as database pools
    are intentionally excluded and have explicit shutdown hooks. Every reset
    is attempted before the original error or a group of errors is raised.
    """
    callbacks = list(_runtime_reset_callbacks(clear_strategy_cache=clear_strategy_cache))
    if strategy is not None:
        callbacks.append(("strategy.reset_runtime_state", lambda: _reset_strategy_runtime(strategy)))
    executed: list[str] = []
    errors: list[Exception] = []
    for name, callback in callbacks:
        try:
            callback()
            executed.append(name)
        except Exception as exc:
            exc.add_note(f"runtime state cleanup: {name}")
            errors.append(exc)
    if errors:
        if len(errors) == 1:
            raise errors[0]
        raise ExceptionGroup("runtime state cleanup failed", errors)
    return tuple(executed)


__all__ = ["reset_runtime_resources", "reset_runtime_state"]
