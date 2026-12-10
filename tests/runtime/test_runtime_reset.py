from __future__ import annotations

from types import SimpleNamespace

import pytest

from runtime_lifecycle.reset import reset_runtime_state
from strategies.runtime_resolver import load_strategy_cached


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
        "app.runtime_reset._runtime_reset_callbacks",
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


def test_legacy_reset_and_application_entry_use_the_same_callback_assembly():
    from app.runtime_reset import reset_runtime_state as application_reset

    assert reset_runtime_state is application_reset
    assert application_reset(clear_strategy_cache=False) == reset_runtime_state(clear_strategy_cache=False)


def test_runtime_reset_clears_explicit_process_globals() -> None:
    executed = reset_runtime_state()

    assert "backtest.portfolio_runner.dep_caches" not in executed
    assert "core.frames.schema.clear_dataframe_schema_cache" in executed
    assert "data.mysql_support.clear_mysql_engine_cache" not in executed
    assert "data.trade_calendar.clear_trade_calendar_cache" in executed
    assert "core.contracts.validation.clear_validation_cache" in executed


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
