from __future__ import annotations

import math

import pandas as pd

from backtest.reporting.diagnostic_projection import (
    _build_multi_start_summary,
    _build_trade_concentration,
    _metrics_from_equity,
)


def test_diagnostic_projection_owner_preserves_equity_and_trade_metrics() -> None:
    equity = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-03", "2024-01-02", "2024-01-04"]),
            "sum_net_value": [1.1, 1.0, 1.2],
        }
    )
    trades = pd.DataFrame(
        {
            "stock_code": ["BBB.SZ", "AAA.SZ", "AAA.SZ", "CCC.SZ"],
            "盈亏": [0.10, 0.20, -0.05, 0.05],
        }
    )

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
        return {
            "cum_return": 0.1,
            "annualized_return": 0.2,
            "max_drawdown": 0.05,
            "sharpe_ratio": 1.0,
            "num_days": 4.0,
        }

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
    assert observed == [
        ("20240102", "20240105"),
        ("20240104", "20240109"),
        ("20240108", "20240111"),
    ]
