from __future__ import annotations

import pandas as pd

from tools.multi_strategy_backtest import SummaryCsvWriter, StrategyResult


EXPECTED_SUMMARY_COLUMNS = [
    "module",
    "status",
    "duration_sec",
    "engine",
    "transaction_cost_enabled",
    "cum_return",
    "max_drawdown",
    "final_net_value",
    "trade_count",
    "win_rate",
    "git_commit",
    "git_dirty",
    "run_id",
    "run_meta_path",
    "output_dir",
    "error",
    "timed_out",
    "exit_code",
    "checkpoint_path",
]


def test_summary_csv_writer_writes_header_only(tmp_path):
    output_dir = tmp_path / "multi_strategy"

    with SummaryCsvWriter(output_dir) as writer:
        summary_path = writer.path
    df = pd.read_csv(summary_path)

    assert summary_path.name == "summary.csv"
    assert df.columns.tolist() == EXPECTED_SUMMARY_COLUMNS
    assert df.empty


def test_summary_csv_writer_updates_file_incrementally(tmp_path):
    output_dir = tmp_path / "multi_strategy"
    with SummaryCsvWriter(output_dir) as writer:
        summary_path = writer.path
        writer.write(
            StrategyResult(
                module="strategy_library.generated.alpha",
                status="completed",
                duration=1.25,
                output_dir=output_dir / "_work" / "alpha",
                cum_return=0.1,
                max_drawdown=0.02,
                win_rate=0.5,
            )
        )
        df1 = pd.read_csv(summary_path)

        writer.write(
            StrategyResult(
                module="strategy_library.generated.beta",
                status="failed",
                duration=2.5,
                output_dir=output_dir / "_work" / "beta",
                error="boom",
            )
        )
        df2 = pd.read_csv(summary_path)

    assert df1["module"].tolist() == ["strategy_library.generated.alpha"]
    assert df2["module"].tolist() == ["strategy_library.generated.alpha", "strategy_library.generated.beta"]
    assert df2.loc[1, "status"] == "failed"
    assert df2.loc[1, "error"] == "boom"


def test_summary_csv_writer_write_many_includes_win_rate(tmp_path):
    output_dir = tmp_path / "multi_strategy"
    with SummaryCsvWriter(output_dir) as writer:
        summary_path = writer.path
        writer.write_many(
            [
                StrategyResult(
                    module="strategy_library.generated.alpha",
                    status="completed",
                    duration=1.234567,
                    output_dir=output_dir / "_work" / "alpha",
                    engine="slot",
                    transaction_cost_enabled=True,
                    cum_return=0.12,
                    max_drawdown=0.05,
                    final_net_value=1.12,
                    trade_count=3,
                    win_rate=0.6,
                    git_commit="abc123",
                    git_dirty=False,
                    run_id="run_alpha",
                    run_meta_path=output_dir / "run_meta" / "run_alpha.json",
                )
            ]
        )

    df = pd.read_csv(summary_path)

    assert df.columns.tolist() == EXPECTED_SUMMARY_COLUMNS
    assert df.loc[0, "engine"] == "slot"
    assert df.loc[0, "transaction_cost_enabled"] == 1
    assert df.loc[0, "win_rate"] == 0.6
