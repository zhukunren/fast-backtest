from __future__ import annotations

from runtime_lifecycle.reset import reset_runtime_state
from strategies.runtime_resolver import load_strategy_cached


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

    executed = reset_runtime_state(
        strategy=Strategy(),
        clear_strategy_cache=False,
    )
    second = load_strategy_cached("strategy_library.builtin.offline_smoke")

    assert "strategies.runtime_resolver.clear_loaded_strategy_cache" not in executed
    assert "strategy.reset_runtime_state" in executed
    assert strategy_reset_calls == ["called"]
    assert second is first


def test_factory_strategy_reset_clears_module_lru_cache():
    from strategy_library.generated.codex_2024_2026_qualified_reclaim_chase import Strategy, _board_timing_builder

    _board_timing_builder.cache_clear()
    _board_timing_builder("BKTEST")
    assert _board_timing_builder.cache_info().currsize == 1

    Strategy().reset_runtime_state()

    assert _board_timing_builder.cache_info().currsize == 0
