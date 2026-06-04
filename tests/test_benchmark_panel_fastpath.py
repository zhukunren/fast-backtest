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
            "stage_timings_sec": {"backtest_all_stocks": 9.0, "batch_panel_preload": 2.0},
        },
        {
            "panel_source": "summary_table",
            "panel_inject_market_rank": False,
            "elapsed_sec": 5.0,
            "profile_wall_sec": 6.0,
            "signal_stock_count": 2,
            "final_net_value": 1.23,
            "stage_timings_sec": {"backtest_all_stocks": 4.0, "batch_panel_preload": 1.0},
        },
    ]

    grouped = {
        "off": bench._summarize_runs([runs[0]]),
        "summary_table": bench._summarize_runs([runs[1]]),
    }

    assert bench._compare_to_baseline(runs, tolerance=1e-10)["ok"] is True
    assert bench._speedups(grouped)["summary_table"]["elapsed_median_speedup"] == 2.0
    assert grouped["summary_table"]["backtest_all_stocks_sec"]["median"] == 4.0
    assert grouped["summary_table"]["stage_timings_sec"]["batch_panel_preload"]["median"] == 1.0


def test_panel_benchmark_mode_plan_accepts_inject_alias() -> None:
    args = bench.build_parser().parse_args(["--modes", "off,parquet,summary_table_inject_rank"])

    assert bench._mode_plan(args) == [("off", False), ("parquet", False), ("summary_table", True)]


def test_profile_command_passes_panel_arguments(tmp_path) -> None:
    args = bench.build_parser().parse_args(
        [
            "--panel-path",
            "data/panel_cache/stock_daily",
            "--panel-read-workers",
            "3",
        ]
    )

    cmd = bench._profile_command(
        args,
        strategy="strategy_library/generated/example.py",
        offset_days=20,
        json_out=tmp_path / "profile.json",
        panel_source="parquet",
        panel_inject_market_rank=True,
    )

    assert "--panel-source" in cmd
    assert cmd[cmd.index("--panel-source") + 1] == "parquet"
    assert cmd[cmd.index("--panel-path") + 1] == "data/panel_cache/stock_daily"
    assert cmd[cmd.index("--panel-read-workers") + 1] == "3"
    assert cmd[cmd.index("--panel-inject-market-rank") + 1] == "1"
