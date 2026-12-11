from __future__ import annotations

import math
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.decisions import SignalDecisionArtifacts
from backtest.reporting.diagnostics import (
    attach_multi_start_to_diagnostic_report,
    build_backtest_multi_start_summary,
    build_backtest_single_run_report,
)
from tests.support.run_result_factory import curve_result, ledger_execution, vectorized_execution

pytestmark = pytest.mark.unit


def _make_base_artifacts():
    signal_daily_summary_df = pd.DataFrame(
        {"trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]), "signal_count": [10, 12]}
    )
    trade_segments_summary_df = pd.DataFrame(
        {"实际交易段交易笔数": [4], "实际交易段平均每笔收益率": [0.075], "实际交易段胜率": [0.75]}
    )
    return signal_daily_summary_df, trade_segments_summary_df


def test_backtest_report_computes_concentration_metrics():
    signal_daily_summary_df, trade_segments_summary_df = _make_base_artifacts()
    merged_df = pd.DataFrame(
        {"trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]), "sum_net_value": [1.0, 1.225, 1.55]}
    )
    return_date_with_returns_dict = {
        "slot_01": pd.DataFrame(
            {"trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]), "net_value": [1.0, 1.4, 2.0]}
        ),
        "slot_02": pd.DataFrame(
            {"trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]), "net_value": [1.0, 1.05, 1.1]}
        ),
    }
    trade_segments_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
            "stock_code": ["AAA.SZ", "BBB.SZ", "AAA.SZ", "CCC.SZ"],
            "盈亏": [0.20, 0.10, -0.05, 0.05],
        }
    )

    report = build_backtest_single_run_report(
        result=curve_result(
            equity_curve=merged_df,
            decision_artifacts=SignalDecisionArtifacts(daily_summary_df=signal_daily_summary_df),
            execution=vectorized_execution(
                processed_frames=return_date_with_returns_dict,
                trade_segments_df=trade_segments_df,
                trade_segments_summary_df=trade_segments_summary_df,
            ),
            start_time="20240102",
            end_time="20240104",
        )
    )

    assert math.isclose(float(report["metrics"]["cum_return"]), 0.55, rel_tol=0.0, abs_tol=1e-12)
    assert math.isclose(float(report["concentration"]["top1_slot_profit_share"]), 1.0 / 1.1, rel_tol=0.0, abs_tol=1e-12)
    assert math.isclose(float(report["concentration"]["drop_top1_cum_return"]), 0.05, rel_tol=0.0, abs_tol=1e-12)
    assert math.isclose(
        float(report["concentration"]["trade_return_hhi"]), 0.42857142857142855, rel_tol=0.0, abs_tol=1e-12
    )
    assert math.isclose(
        float(report["concentration"]["top_decile_trimmed_avg_trade_return"]),
        (0.10 + 0.05 - 0.05) / 3.0,
        rel_tol=0.0,
        abs_tol=1e-12,
    )
    assert math.isclose(
        float(report["trade_diagnostics"]["stock_equal_avg_trade_return"]), 0.075, rel_tol=0.0, abs_tol=1e-12
    )
    assert report["concentration"]["stock_contributions"][0]["stock_code"] == "AAA.SZ"
    assert math.isclose(
        float(report["concentration"]["stock_contributions"][0]["positive_return_share"]),
        0.5,
        rel_tol=0.0,
        abs_tol=1e-12,
    )


def test_backtest_report_uses_portfolio_fills_when_trade_segments_absent():
    merged_df = pd.DataFrame(
        {"trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]), "sum_net_value": [1.0, 1.01, 1.02]}
    )
    fills_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-03", "2024-01-04", "2024-01-04"]),
            "stock_code": ["AAA.SZ", "AAA.SZ", "BBB.SZ"],
            "side": ["buy", "sell", "buy"],
            "qty": [100, 100, 200],
            "price": [10.0, 11.0, 20.0],
        }
    )

    report = build_backtest_single_run_report(
        result=curve_result(
            equity_curve=merged_df,
            decision_artifacts=None,
            execution=ledger_execution(
                fills_df=fills_df,
                daily_state_df=pd.DataFrame(
                    {
                        "trade_date": pd.to_datetime(["2024-01-02"]),
                        "active_position_count": [1],
                        "active_symbols": ["AAA.SZ"],
                        "buying_power": [900.0],
                    }
                ),
            ),
            start_time="20240102",
            end_time="20240104",
        )
    )

    assert report["trade_diagnostics"]["trade_count"] == 3.0
    assert report["trade_diagnostics"]["fill_count"] == 3.0
    assert report["trade_diagnostics"]["buy_fill_count"] == 2.0
    assert report["trade_diagnostics"]["sell_fill_count"] == 1.0
    assert report["trade_diagnostics"]["traded_stock_count"] == 2.0
    assert report["portfolio_fills_head"][0]["stock_code"] == "AAA.SZ"
    assert report["portfolio_daily_state_head"][0]["active_symbols"] == "AAA.SZ"
    assert report["concentration"]["fill_stock_contributions"][0]["stock_code"] == "AAA.SZ"


def test_backtest_report_summarizes_multi_start_robustness():
    signal_daily_summary_df, trade_segments_summary_df = _make_base_artifacts()
    merged_df = pd.DataFrame(
        {
            "trade_date": pd.bdate_range("2024-01-02", periods=12),
            "sum_net_value": [1.0, 1.02, 1.03, 1.01, 1.05, 1.08, 1.06, 1.04, 1.09, 1.07, 1.10, 1.12],
        }
    )

    window_metrics = {
        "20240102": {
            "cum_return": 0.30,
            "annualized_return": 0.40,
            "max_drawdown": 0.10,
            "sharpe_ratio": 1.8,
            "num_days": 4,
        },
        "20240104": {
            "cum_return": 0.10,
            "annualized_return": 0.20,
            "max_drawdown": 0.08,
            "sharpe_ratio": 1.3,
            "num_days": 4,
        },
        "20240108": {
            "cum_return": -0.20,
            "annualized_return": -0.10,
            "max_drawdown": 0.25,
            "sharpe_ratio": -0.4,
            "num_days": 4,
        },
        "20240112": {
            "cum_return": 0.05,
            "annualized_return": 0.10,
            "max_drawdown": 0.06,
            "sharpe_ratio": 0.9,
            "num_days": 4,
        },
    }

    def runner(start_time: str, end_time: str) -> dict[str, float]:
        _ = end_time
        return window_metrics[start_time]

    report = build_backtest_single_run_report(
        result=curve_result(
            equity_curve=merged_df,
            decision_artifacts=SignalDecisionArtifacts(daily_summary_df=signal_daily_summary_df),
            execution=vectorized_execution(trade_segments_summary_df=trade_segments_summary_df),
            start_time="20240102",
            end_time="20240117",
        )
    )
    multi_start = build_backtest_multi_start_summary(
        merged_df=merged_df,
        multi_start_runner=runner,
        multi_start_enabled=True,
        multi_start_step_days=2,
        multi_start_window_days=4,
        multi_start_max_starts=4,
        robust_lambda=0.5,
        robust_gamma=1.0,
    )
    assert multi_start is not None
    report = attach_multi_start_to_diagnostic_report(report, multi_start_summary=multi_start)

    multi_start = report["multi_start"]
    assert multi_start is not None
    assert int(multi_start["window_count"]) == 4
    assert math.isclose(float(multi_start["mean_train_annualized_return"]), 0.30, rel_tol=0.0, abs_tol=1e-12)
    assert math.isclose(float(multi_start["std_train_annualized_return"]), 0.10, rel_tol=0.0, abs_tol=1e-12)
    assert math.isclose(float(multi_start["mean_oos_annualized_return"]), 0.0, rel_tol=0.0, abs_tol=1e-12)
    assert math.isclose(float(multi_start["oos_gap"]), 0.30, rel_tol=0.0, abs_tol=1e-12)
    assert math.isclose(float(multi_start["robust_score"]), -0.05, rel_tol=0.0, abs_tol=1e-12)
    issue_types = {item["issue_type"] for item in report["issues"]}
    assert "worst_start_negative" in issue_types
    assert "multi_start_unstable" in issue_types
