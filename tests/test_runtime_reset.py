from __future__ import annotations

from core.runtime_reset import reset_runtime_state
from core.strategy_runtime import load_strategy_cached


def test_runtime_reset_clears_loaded_strategy_cache():
    first = load_strategy_cached("strategies.builtin.offline_smoke")
    second = load_strategy_cached("strategies.builtin.offline_smoke")
    assert first is second

    reset_runtime_state()

    third = load_strategy_cached("strategies.builtin.offline_smoke")
    assert third is not first


def test_factory_strategy_reset_clears_module_lru_cache():
    from strategies.generated.focus_medium_frontier_i6 import Strategy, _board_timing_builder

    _board_timing_builder.cache_clear()
    _board_timing_builder("BKTEST")
    assert _board_timing_builder.cache_info().currsize == 1

    Strategy().reset_runtime_state()

    assert _board_timing_builder.cache_info().currsize == 0
