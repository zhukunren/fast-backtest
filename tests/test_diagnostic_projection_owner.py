from __future__ import annotations

import math

import pandas as pd
import pytest

from backtest.reporting.diagnostic_projection import (
    _build_multi_start_summary,
    _build_trade_concentration,
    _metrics_from_equity,
)
from backtest.reporting.iteration_observations import _build_iteration_observations


def test_iteration_observations_use_full_tables_and_trading_session_spans() -> None:
    calendar = pd.DataFrame({"trade_date": pd.to_datetime(["2024-04-02", "2024-03-28", "2024-04-01", "2024-03-29"])})
    trades = pd.DataFrame(
        {
            "买入日": ["2024-03-28", "2024-04-01", "2024-03-01"],
            "卖出日": ["2024-04-01", "2024-04-02", None],
            "卖出原因": ["signal", "stop_loss", "private_reason_not_disclosed"],
        }
    )
    fills = pd.DataFrame(
        {"commission": [1.2, 0.0], "stamp_tax": [0.5, 0.0], "slippage_cost": [0.3, 0.0], "total_cost": [1.7, 0.0]}
    )
    costs = pd.DataFrame({"cost_drag_pct": [1.0, 2.0, 3.0, 4.0, 5.0, 99.0]})
    original = trades.copy(deep=True)

    observations = _build_iteration_observations(trades, fills, costs, calendar)

    holding, cost = observations["holding"], observations["cost"]
    assert holding["trade_segment_count"] == 3
    assert holding["span_sample_count"] == 2
    assert holding["mean_span_sessions"] == 1.5
    assert holding["median_span_sessions"] == 1.5
    assert holding["p90_span_sessions"] == pytest.approx(1.9)
    assert holding["exit_reason_sample_count"] == 3
    assert holding["signal_exit_count"] == holding["stop_loss_exit_count"] == holding["other_exit_count"] == 1
    assert "private_reason_not_disclosed" not in str(observations)
    assert cost["summary_portfolio_count"] == 6
    assert cost["max_reported_cost_drag_pct"] == 99.0
    assert cost["fee_cost"] == 1.7
    assert cost["total_cost"] == 2.0
    pd.testing.assert_frame_equal(trades, original)


def test_iteration_observations_keep_unmeasured_costs_and_durations_missing() -> None:
    assert _build_iteration_observations(None, None, None, None) == {"selection": {}, "holding": {}, "cost": {}}
    trades = pd.DataFrame({"hold_days": [2.0, float("inf"), -1.0], "sell_reason": [None, None, None]})
    fills = pd.DataFrame({"commission": [0.0, 0.0], "total_cost": [1.0, float("nan")]})
    result = _build_iteration_observations(trades, fills, pd.DataFrame(), None)
    assert result["holding"]["span_sample_count"] == 1
    assert result["holding"]["mean_span_sessions"] == 2.0
    assert "signal_exit_count" not in result["holding"]
    assert result["cost"] == {"commission": 0.0}
    assert result["selection"] == {"fill_count": 2}
    nullable_fills = pd.DataFrame({"commission": pd.Series([1.0, pd.NA], dtype="Float64")})
    nullable_summary = pd.DataFrame({"cost_drag_pct": pd.Series([0.1, pd.NA], dtype="Float64")})
    nullable = _build_iteration_observations(None, nullable_fills, nullable_summary, None)
    assert nullable["cost"] == {"summary_portfolio_count": 2}


def test_diagnostic_projection_owner_preserves_equity_and_trade_metrics() -> None:
    equity = pd.DataFrame(
        {"trade_date": pd.to_datetime(["2024-01-03", "2024-01-02", "2024-01-04"]), "sum_net_value": [1.1, 1.0, 1.2]}
    )
    trades = pd.DataFrame({"stock_code": ["BBB.SZ", "AAA.SZ", "AAA.SZ", "CCC.SZ"], "盈亏": [0.10, 0.20, -0.05, 0.05]})

    metrics = _metrics_from_equity(equity.sort_values("trade_date", kind="mergesort"))
    concentration = _build_trade_concentration(trades)

    assert math.isclose(metrics["cum_return"], 0.2, rel_tol=0.0, abs_tol=1e-12)
    assert math.isclose(concentration["trade_return_hhi"], 0.42857142857142855, rel_tol=0.0, abs_tol=1e-12)
    assert concentration["stock_contributions"][0]["stock_code"] == "AAA.SZ"


def test_diagnostic_projection_owner_builds_deterministic_multi_start_summary() -> None:
    dates = pd.DatetimeIndex(pd.bdate_range("2024-01-02", periods=8))
    observed: list[tuple[str, str]] = []

    def runner(start: str, end: str) -> dict[str, float]:
        observed.append((start, end))
        return {"cum_return": 0.1, "annualized_return": 0.2, "max_drawdown": 0.05, "sharpe_ratio": 1.0, "num_days": 4.0}

    summary = _build_multi_start_summary(
        dates,
        runner=runner,
        enabled=True,
        step_days=2,
        window_days=4,
        max_starts=3,
        robust_lambda=0.5,
        robust_gamma=1.0,
    )

    assert summary is not None
    assert summary["window_count"] == 3
    assert summary["robust_score"] == 0.2
    assert observed == [("20240102", "20240105"), ("20240104", "20240109"), ("20240108", "20240111")]


@pytest.mark.parametrize("mode", ["curve", "assess"])
def test_result_observations_are_available_without_reports(mode) -> None:
    from core.iteration_diagnostics import build_iteration_diagnostics
    from tests_support.run_result_factory import assess_result, curve_result, ledger_execution

    calendar = pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"])})
    fills = pd.DataFrame(
        {
            "stock_code": ["AAA.SZ"],
            "side": ["buy"],
            "commission": [1.0],
            "stamp_tax": [0.0],
            "slippage_cost": [0.5],
            "total_cost": [1.0],
        }
    )
    risk_fills = fills.assign(side="sell", commission=2.0, total_cost=2.0)
    trades = pd.DataFrame({"hold_days": [1.0], "sell_reason": ["signal"], "盈亏": [0.1]})
    execution = ledger_execution(
        equity_curve=calendar, fills_df=fills, risk_fills_df=risk_fills, trade_segments_df=trades
    )
    result = (
        curve_result(equity_curve=calendar, execution=execution)
        if mode == "curve"
        else assess_result(execution=execution)
    )
    feedback = build_iteration_diagnostics(metrics={}, strategy_spec={}, run_diagnostics=result.diagnostics.values)
    assert feedback["selection"]["observations"]["fill_count"] == 2
    assert feedback["selection"]["observations"]["traded_stock_count"] == 1
    assert feedback["holding"]["observations"]["mean_span_sessions"] == 1.0
    assert feedback["cost"]["observations"]["total_cost"] == 4.0
    assert feedback["cost"]["observations"]["commission"] == 3.0


def test_result_observations_distinguish_empty_ledger_from_missing_execution() -> None:
    from tests_support.run_result_factory import assess_result, ledger_execution

    empty = assess_result(execution=ledger_execution())
    missing = assess_result()
    assert empty.diagnostics.values["iteration_observations"]["selection"]["fill_count"] == 0
    assert "fill_count" not in missing.diagnostics.values["iteration_observations"]["selection"]
