from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.artifacts import build_portfolio_artifacts
from ai.backtest_executor import BacktestExecutor
from backtest.run_result import PortfolioRunResult


def test_backtest_executor_exposes_run_result_and_diagnostics(monkeypatch, tmp_path: Path):
    strategy = SimpleNamespace(trade_function=lambda df: df)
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
    monkeypatch.setattr("ai.backtest_executor.load_strategy", lambda path: strategy)
    monkeypatch.setattr("ai.backtest_executor.get_config", lambda: cfg)
    monkeypatch.setattr("ai.backtest_executor.get_strategy_spec", lambda module: SimpleNamespace(top_n=1))
    monkeypatch.setattr("ai.backtest_executor.get_strategy_risk_config", lambda module: SimpleNamespace(enabled=False))
    monkeypatch.setattr(
        "ai.backtest_executor.get_execution_policy",
        lambda current_cfg: SimpleNamespace(
            buy_timing="next_open",
            sell_timing="signal_close",
            shift_t1_sell=False,
            allow_intraday=False,
        ),
    )

    def fake_run_portfolio_backtest_result(**kwargs):
        store = kwargs["store"]
        store.signals.backtest_summary_df = pd.DataFrame({"交易笔数": [4]})
        store.portfolio.return_date_with_returns_dict = {
            "slot_01": pd.DataFrame(
                {
                    "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                    "net_value": [1.0, 1.1, 1.2],
                }
            )
        }
        store.portfolio.trade_segments_df = pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "BBB.SZ", "AAA.SZ", "CCC.SZ"],
                "盈亏": [0.10, 0.05, -0.02, 0.03],
            }
        )
        merged_df = pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "sum_net_value": [1.0, 1.1, 1.2],
            }
        )
        return PortfolioRunResult(
            mode="curve",
            data=merged_df,
            artifacts=build_portfolio_artifacts(store=store),
            signal_stock_count=3,
            duration_sec=0.12,
        )

    monkeypatch.setattr("ai.backtest_executor.run_portfolio_backtest_result", fake_run_portfolio_backtest_result)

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
    executor._store = SimpleNamespace(signals=SimpleNamespace(backtest_summary_df=None))

    out = executor.get_summary_df()

    assert out is not None
    assert int(out.loc[0, "交易笔数"]) == 7
    assert out is not summary_df
