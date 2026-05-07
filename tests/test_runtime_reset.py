from __future__ import annotations

import pandas as pd

from backtest.signal import board_cache
from core.constants import COL_STOCK_CODE, COL_TRADE_DATE
from core import market_timing
from core.runtime_reset import reset_runtime_state
from core.strategy_runtime import load_strategy_cached


def setup_function() -> None:
    reset_runtime_state()


def _seed_timing_and_board_caches() -> None:
    timing_df = pd.DataFrame(
        {
            COL_TRADE_DATE: pd.to_datetime(["2024-01-02", "2024-01-03"]),
            COL_STOCK_CODE: ["AAA.SZ", "AAA.SZ"],
        }
    )

    def build_time_ok(_stock_code: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                COL_TRADE_DATE: pd.to_datetime(["2024-01-02", "2024-01-03"]),
                "time_ok": [True, False],
            }
        )

    def build_board_time_ok(_board_code: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                COL_TRADE_DATE: pd.to_datetime(["2024-01-02", "2024-01-03"]),
                "board_time_ok": [True, False],
            }
        )

    market_timing.apply_timing_filter(
        timing_df,
        build_time_ok=build_time_ok,
        use_index_timing=True,
        apply_filter=True,
    )
    board_cache.get_board_time_series_cached(build_board_time_ok, "BK001")


def test_runtime_reset_clears_loaded_strategy_cache():
    first = load_strategy_cached("strategies.builtin.offline_smoke")
    second = load_strategy_cached("strategies.builtin.offline_smoke")
    assert first is second

    reset_runtime_state()

    third = load_strategy_cached("strategies.builtin.offline_smoke")
    assert third is not first


def test_runtime_reset_always_clears_board_and_timing_caches() -> None:
    _seed_timing_and_board_caches()

    assert market_timing.get_timing_cache_size() == 1
    assert board_cache.get_board_time_cache_size() == 1

    executed = reset_runtime_state()

    assert "core.market_timing.clear_timing_cache" in executed
    assert "backtest.portfolio_runner.dep_caches" in executed
    assert "backtest.signal.board_cache.clear_board_time_cache" in executed
    assert "core.dataframe_schema.clear_dataframe_schema_cache" in executed
    assert "core.market_timing.clear_board_member_cache" in executed
    assert "data.mysql_support.clear_mysql_engine_cache" in executed
    assert "data.trade_calendar.clear_trade_calendar_cache" in executed
    assert "core.validation.clear_validation_cache" in executed
    assert market_timing.get_timing_cache_size() == 0
    assert board_cache.get_board_time_cache_size() == 0


def test_runtime_reset_can_keep_strategy_module_cache_while_clearing_other_runtime_state() -> None:
    first = load_strategy_cached("strategies.builtin.offline_smoke")
    _seed_timing_and_board_caches()
    strategy_reset_calls: list[str] = []

    class Strategy:
        def reset_runtime_state(self) -> None:
            strategy_reset_calls.append("called")

    executed = reset_runtime_state(
        strategy=Strategy(),
        clear_strategy_cache=False,
    )
    second = load_strategy_cached("strategies.builtin.offline_smoke")

    assert "core.strategy_runtime.clear_loaded_strategy_cache" not in executed
    assert "core.market_timing.clear_timing_cache" in executed
    assert "backtest.signal.board_cache.clear_board_time_cache" in executed
    assert "strategy.reset_runtime_state" in executed
    assert strategy_reset_calls == ["called"]
    assert market_timing.get_timing_cache_size() == 0
    assert board_cache.get_board_time_cache_size() == 0
    assert second is first


def test_factory_strategy_reset_clears_module_lru_cache():
    from strategies.generated.focus_medium_frontier_i6 import Strategy, _board_timing_builder

    _board_timing_builder.cache_clear()
    _board_timing_builder("BKTEST")
    assert _board_timing_builder.cache_info().currsize == 1

    Strategy().reset_runtime_state()

    assert _board_timing_builder.cache_info().currsize == 0
