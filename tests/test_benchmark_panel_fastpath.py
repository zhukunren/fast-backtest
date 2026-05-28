from __future__ import annotations

import pytest

from tools import benchmark_panel_fastpath as bench


pytestmark = pytest.mark.unit


def test_panel_benchmark_summarizes_consistency_and_speedup() -> None:
    runs = [
        {
            "panel_source": "off",
            "panel_inject_market_rank": False,
            "elapsed_sec": 10.0,
            "profile_wall_sec": 11.0,
            "signal_stock_count": 2,
            "final_net_value": 1.23,
            "stage_timings_sec": {"backtest_all_stocks": 9.0},
        },
        {
            "panel_source": "summary_table",
            "panel_inject_market_rank": False,
            "elapsed_sec": 5.0,
            "profile_wall_sec": 6.0,
            "signal_stock_count": 2,
            "final_net_value": 1.23,
            "stage_timings_sec": {"backtest_all_stocks": 4.0},
        },
    ]

    grouped = {
        "off": bench._summarize_runs([runs[0]]),
        "summary_table": bench._summarize_runs([runs[1]]),
    }

    assert bench._compare_to_baseline(runs, tolerance=1e-10)["ok"] is True
    assert bench._speedups(grouped)["summary_table"]["elapsed_median_speedup"] == 2.0
    assert grouped["summary_table"]["backtest_all_stocks_sec"]["median"] == 4.0


def test_panel_benchmark_mode_plan_accepts_inject_alias() -> None:
    args = bench.build_parser().parse_args(["--modes", "off,summary_table_inject_rank"])

    assert bench._mode_plan(args) == [("off", False), ("summary_table", True)]
