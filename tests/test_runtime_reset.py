from __future__ import annotations

from types import SimpleNamespace

import pytest

from runtime_lifecycle.reset import reset_runtime_resources, reset_runtime_state
from strategies.runtime_resolver import load_strategy_cached


@pytest.mark.parametrize("failed", ["execution_cache", "plan_cache", "first_lease"])
def test_resource_reset_attempts_every_resource_before_raising(failed: str) -> None:
    calls: list[str] = []
    error = RuntimeError(failed)

    def release(name: str) -> None:
        calls.append(name)
        if name == failed:
            raise error

    with pytest.raises(RuntimeError) as raised:
        reset_runtime_resources(
            execution_cache=SimpleNamespace(clear=lambda: release("execution_cache")),
            plan_cache=SimpleNamespace(clear=lambda: release("plan_cache")),
            leases=(
                SimpleNamespace(close=lambda: release("first_lease")),
                SimpleNamespace(close=lambda: release("last_lease")),
            ),
        )
    assert raised.value is error
    assert calls == ["execution_cache", "plan_cache", "first_lease", "last_lease"]


def test_resource_reset_closes_an_aliased_lease_once() -> None:
    calls: list[str] = []
    lease = SimpleNamespace(close=lambda: calls.append("closed"))
    assert reset_runtime_resources(leases=(lease, lease)) == ("lease.close:SimpleNamespace",)
    assert calls == ["closed"]


def test_resource_reset_continues_after_a_broken_resource_method() -> None:
    error = RuntimeError("cannot access close")
    calls: list[str] = []

    class BrokenLease:
        @property
        def close(self):
            raise error

    with pytest.raises(RuntimeError) as raised:
        reset_runtime_resources(leases=(BrokenLease(), SimpleNamespace(close=lambda: calls.append("last"))))
    assert raised.value is error
    assert calls == ["last"]


def test_resource_reset_preserves_all_errors_after_attempting_cleanup() -> None:
    first_error = RuntimeError("execution cache")
    last_error = ValueError("last lease")

    def fail(error: Exception) -> None:
        raise error

    with pytest.raises(ExceptionGroup) as raised:
        reset_runtime_resources(
            execution_cache=SimpleNamespace(clear=lambda: fail(first_error)),
            leases=(SimpleNamespace(close=lambda: fail(last_error)),),
        )
    assert raised.value.exceptions == (first_error, last_error)
    assert "execution_cache.clear" in first_error.__notes__[0]
    assert "lease.close:SimpleNamespace" in last_error.__notes__[0]


def test_host_cleanup_mode_reports_successes_and_logs_failures(caplog) -> None:
    error = RuntimeError("lease failed")

    def fail() -> None:
        raise error

    executed = reset_runtime_resources(
        execution_cache=SimpleNamespace(clear=lambda: None),
        leases=(SimpleNamespace(close=fail), SimpleNamespace(close=lambda: None)),
        raise_on_error=False,
    )
    assert executed == ("execution_cache.clear", "lease.close:SimpleNamespace")
    assert len(caplog.records) == 1
    assert caplog.records[0].exc_info[1] is error
    assert "resource=lease.close:SimpleNamespace" in caplog.records[0].message


def test_resource_reset_attempts_remaining_cleanup_when_failure_logging_breaks(monkeypatch) -> None:
    import logging

    error = RuntimeError("execution cache cleanup failed")
    calls: list[str] = []

    def fail() -> None:
        raise error

    def fail_logging(*args, **kwargs) -> None:
        raise OSError("log destination unavailable")

    monkeypatch.setattr(logging.getLogger("runtime_lifecycle.reset"), "warning", fail_logging)
    executed = reset_runtime_resources(
        execution_cache=SimpleNamespace(clear=fail),
        plan_cache=SimpleNamespace(clear=lambda: calls.append("plan")),
        leases=(SimpleNamespace(close=lambda: calls.append("lease")),),
        raise_on_error=False,
    )
    assert calls == ["plan", "lease"]
    assert executed == ("plan_cache.clear", "lease.close:SimpleNamespace")
    assert any("log destination unavailable" in note for note in error.__notes__)


@pytest.mark.parametrize("strategy_fails", [False, True])
def test_state_reset_attempts_later_callbacks_and_strategy_before_raising(monkeypatch, strategy_fails: bool) -> None:
    calls: list[str] = []
    state_error = RuntimeError("state cleanup failed")
    strategy_error = ValueError("strategy cleanup failed")

    def reset_first() -> None:
        calls.append("first")
        raise state_error

    def reset_strategy() -> None:
        calls.append("strategy")
        if strategy_fails:
            raise strategy_error

    monkeypatch.setattr(
        "runtime_lifecycle.reset._runtime_reset_callbacks",
        lambda **kwargs: (("first", reset_first), ("last", lambda: calls.append("last"))),
    )
    with pytest.raises(ExceptionGroup if strategy_fails else RuntimeError) as raised:
        reset_runtime_state(strategy=SimpleNamespace(reset_runtime_state=reset_strategy))
    assert calls == ["first", "last", "strategy"]
    if strategy_fails:
        assert raised.value.exceptions == (state_error, strategy_error)
        assert "strategy.reset_runtime_state" in strategy_error.__notes__[0]
    else:
        assert raised.value is state_error
    assert "first" in state_error.__notes__[0]


def setup_function() -> None:
    reset_runtime_state()


def test_runtime_reset_clears_loaded_strategy_cache():
    first = load_strategy_cached("strategy_library.builtin.offline_smoke")
    second = load_strategy_cached("strategy_library.builtin.offline_smoke")
    assert first is second

    reset_runtime_state()

    third = load_strategy_cached("strategy_library.builtin.offline_smoke")
    assert third is not first


def test_runtime_reset_clears_explicit_process_globals() -> None:
    executed = reset_runtime_state()

    assert "backtest.portfolio_runner.dep_caches" not in executed
    assert "core.dataframe_schema.clear_dataframe_schema_cache" in executed
    assert "data.mysql_support.clear_mysql_engine_cache" not in executed
    assert "data.trade_calendar.clear_trade_calendar_cache" in executed
    assert "core.validation.clear_validation_cache" in executed


def test_runtime_reset_preserves_process_owned_mysql_engine_cache() -> None:
    from data import mysql_support

    engine = object()
    mysql_support._MYSQL_ENGINE_CACHE["mysql://test/runtime"] = engine
    try:
        reset_runtime_state()

        assert mysql_support._MYSQL_ENGINE_CACHE == {"mysql://test/runtime": engine}
    finally:
        mysql_support.clear_mysql_engine_cache()


def test_runtime_reset_can_keep_strategy_module_cache_while_clearing_other_runtime_state() -> None:
    first = load_strategy_cached("strategy_library.builtin.offline_smoke")
    strategy_reset_calls: list[str] = []

    class Strategy:
        def reset_runtime_state(self) -> None:
            strategy_reset_calls.append("called")

    executed = reset_runtime_state(strategy=Strategy(), clear_strategy_cache=False)
    second = load_strategy_cached("strategy_library.builtin.offline_smoke")

    assert "strategies.runtime_resolver.clear_loaded_strategy_cache" not in executed
    assert "strategy.reset_runtime_state" in executed
    assert strategy_reset_calls == ["called"]
    assert second is first
