from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.results import PortfolioArtifacts, PortfolioStageResult, SignalArtifacts
from ai.backtest_executor import BacktestExecutor
from backtest.results import PortfolioRunResult


pytestmark = pytest.mark.integration


def test_backtest_executor_exposes_run_result_and_diagnostics(monkeypatch, tmp_path: Path):
    cfg = SimpleNamespace(
        diagnostics=SimpleNamespace(
            enabled=True,
            multi_start_enabled=False,
            multi_start_step_days=20,
            multi_start_window_days=250,
            multi_start_max_starts=8,
            robust_lambda=0.5,
            robust_gamma=1.0,
        )
    )

    monkeypatch.setattr("ai.backtest_executor.validate_strategy_path_security", lambda path: None)
    monkeypatch.setattr("ai.backtest_executor.get_config", lambda: cfg)

    def fake_run_backtest_session_with_overrides(base_cfg, overrides, **kwargs):
        merged_df = pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "sum_net_value": [1.0, 1.1, 1.2],
            }
        )
        run_result = PortfolioRunResult(
            mode="curve",
            data=merged_df,
            artifacts=PortfolioArtifacts(
                signals=SignalArtifacts(
                    backtest_summary_df=pd.DataFrame({"交易笔数": [4]}),
                ),
                stage=PortfolioStageResult(
                    return_date_with_returns_dict={
                        "slot_01": pd.DataFrame(
                            {
                                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                                "net_value": [1.0, 1.1, 1.2],
                            }
                        )
                    },
                    trade_segments_df=pd.DataFrame(
                        {
                            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                            "stock_code": ["AAA.SZ", "BBB.SZ", "AAA.SZ", "CCC.SZ"],
                            "盈亏": [0.10, 0.05, -0.02, 0.03],
                        }
                    ),
                ),
            ),
            signal_stock_count=3,
            duration_sec=0.12,
        )
        return SimpleNamespace(
            result=run_result,
            ctx=SimpleNamespace(
                cfg=base_cfg,
                meta={"extra": {"status": "completed"}},
            ),
        )

    monkeypatch.setattr(
        "ai.backtest_executor.run_backtest_session_with_overrides",
        fake_run_backtest_session_with_overrides,
    )

    executor = BacktestExecutor()
    merged_df = executor.run(tmp_path / "demo_strategy.py", "20240102", "20240104")

    assert list(merged_df["sum_net_value"]) == [1.0, 1.1, 1.2]
    assert executor.get_run_result() is not None
    assert executor.get_summary_df() is not None
    diagnostics = executor.get_diagnostic_report()
    assert diagnostics is not None
    assert diagnostics["window"]["start_time"] == "20240102"
    assert float(diagnostics["metrics"]["cum_return"]) > 0
    assert int(diagnostics["trade_diagnostics"]["trade_count"]) == 4


def test_backtest_executor_summary_prefers_explicit_assess_result() -> None:
    executor = BacktestExecutor()
    summary_df = pd.DataFrame({"交易笔数": [7]})
    executor._run_result = PortfolioRunResult(mode="assess", data=summary_df)

    out = executor.get_summary_df()

    assert out is not None
    assert int(out.loc[0, "交易笔数"]) == 7
    assert out is not summary_df


def test_backtest_executor_summary_prefers_artifacts_backtest_summary() -> None:
    executor = BacktestExecutor()
    summary_df = pd.DataFrame({"交易笔数": [5]})
    executor._run_result = PortfolioRunResult(
        mode="curve",
        data=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.0]}),
        artifacts=PortfolioArtifacts(
            signals=SignalArtifacts(backtest_summary_df=summary_df),
        ),
    )

    out = executor.get_summary_df()

    assert out is not None
    assert int(out.loc[0, "交易笔数"]) == 5
    assert out is not summary_df
