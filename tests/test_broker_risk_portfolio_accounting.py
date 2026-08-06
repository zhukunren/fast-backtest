from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import sys

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests_support.panel_native_fixtures import (
    run_broker_portfolio_from_frames as run_broker_portfolio,
)
from tests_support.broker_fixtures import (
    make_broker_cfg,
    make_broker_spec,
    make_execution_policy,
)


pytestmark = pytest.mark.integration


def test_broker_risk_control_exports_per_stock_risk_fills(tmp_path: Path):
    cfg = make_broker_cfg(tmp_path)
    cfg.transaction_cost.enable = True
    cfg.transaction_cost.commission_rate = 0.001
    cfg.transaction_cost.min_commission = 1.0
    cfg.transaction_cost.stamp_duty_rate = 0.001
    cfg.transaction_cost.slippage_bps = 10.0
    spec = make_broker_spec()
    policy = make_execution_policy()
    risk_cfg = SimpleNamespace(
        enabled=True,
        enable_nv=False,
        enable_dd=True,
        warn_dd=-0.05,
        danger_dd=-0.10,
        lock_dd=-0.20,
        nv_warn=0.9,
        nv_danger=0.8,
        nv_clear=0.5,
        nv_ratios=(1.0, 0.8, 0.5, 0.3),
        dd_ratios=(1.0, 0.8, 0.5, 0.3),
    )

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    d3 = pd.Timestamp("2024-01-05")
    trade_days = [d0, d1, d2, d3]
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0],
            "stock_code": ["AAA.SZ"],
            "direction": ["buy"],
            "score": [1.0],
        }
    )
    price_frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["AAA.SZ"] * 4,
                "open": [10.0, 10.0, 7.0, 7.0],
                "high": [10.2, 10.1, 7.2, 7.1],
                "low": [9.8, 6.8, 6.9, 6.8],
                "close": [10.0, 7.0, 7.0, 7.0],
                "volume": [10000.0, 10000.0, 10000.0, 10000.0],
                "direction": ["buy", "", "", "sell"],
            }
        )
    }

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
        risk_cfg=risk_cfg,
    )

    assert result.fills_df is not None
    strategy_fills = result.fills_df.loc[result.fills_df["side"].astype(str) == "buy"].copy()
    assert not strategy_fills.empty
    risk_fills_df = result.risk_fills_df
    assert isinstance(risk_fills_df, pd.DataFrame)
    assert not risk_fills_df.empty
    assert set(risk_fills_df["source"].astype(str)) == {"risk"}
    assert set(risk_fills_df["side"].astype(str)) == {"sell"}
    risk_row = risk_fills_df.iloc[0]
    risk_qty = int(risk_row["qty"])
    assert 60 <= risk_qty <= 70
    assert float(risk_row["commission"]) > 0
    assert float(risk_row["slippage_cost"]) > 0
    assert float(risk_row["before_ratio"]) > float(risk_row["after_ratio"])
    assert str(risk_row["risk_reason"]) == "回撤风控触发"
    assert str(risk_row["dd_state"]) in {"WARNING", "DANGER", "LOCK"}
    assert "风控调仓" in str(risk_row["note"])

    buy_qty = int(strategy_fills.iloc[0]["qty"])
    remaining_qty = buy_qty - risk_qty
    merged = result.merged_df.copy()
    risk_day = pd.Timestamp(risk_row["trade_date"]).normalize()
    merged["trade_date"] = pd.to_datetime(merged["trade_date"], errors="coerce").dt.normalize()
    day_row = merged.loc[merged["trade_date"].eq(risk_day)].iloc[0]
    raw_ratio = float(day_row["utilization_rate_raw"])
    effective_ratio = float(day_row["effective_position_ratio"])
    expected_remaining = int(buy_qty * (effective_ratio / raw_ratio))
    assert remaining_qty == expected_remaining
    assert float(day_row["utilization_rate"]) == pytest.approx(
        float(day_row["position_value"]) / float(day_row["equity"])
    )
    assert effective_ratio < raw_ratio
    assert float(day_row["cash"]) + float(day_row["position_value"]) == pytest.approx(
        float(day_row["equity"])
    )
    assert float(risk_row["cash_before"]) + float(risk_row["cash_delta"]) == pytest.approx(
        float(risk_row["cash_after"])
    )
    expected_risk_cost = (
        float(risk_row["commission"])
        + float(risk_row["stamp_tax"])
        + float(risk_row["slippage_cost"])
    )
    assert float(day_row["risk_total_cost"]) == pytest.approx(expected_risk_cost)
    assert float(day_row["risk_commission"]) == pytest.approx(float(risk_row["commission"]))
    assert float(day_row["risk_stamp_tax"]) == pytest.approx(float(risk_row["stamp_tax"]))
    assert float(day_row["risk_slippage_cost"]) == pytest.approx(float(risk_row["slippage_cost"]))
    assert float(day_row["cash"]) == pytest.approx(float(risk_row["cash_after"]))
    assert float(day_row["position_value"]) == pytest.approx(remaining_qty * 7.0)
    assert float(day_row["equity"]) == pytest.approx(
        float(risk_row["cash_after"]) + remaining_qty * 7.0
    )
    snapshots_by_date = {
        pd.Timestamp(item["trade_date"]).normalize(): item
        for item in result.daily_position_snapshots
    }
    risk_positions = snapshots_by_date[risk_day]["positions"]
    assert len(risk_positions) == 1
    assert int(risk_positions[0]["qty"]) == remaining_qty

    published = pd.concat([result.fills_df, result.risk_fills_df], ignore_index=True)
    published["_order_num"] = pd.to_numeric(
        published["order_id"].astype(str).str.extract(r"(\d+)$", expand=False),
        errors="raise",
    )
    published = published.sort_values(["trade_date", "_order_num"], kind="mergesort")
    held = 0
    for fill in published.itertuples(index=False):
        held += int(fill.qty) if str(fill.side) == "buy" else -int(fill.qty)
        assert held >= 0


def test_broker_portfolio_return_is_not_diluted_when_risk_cap_matches_raw_exposure(
    tmp_path: Path,
):
    cfg = make_broker_cfg(tmp_path, max_gross_exposure=0.5)
    cfg.portfolio.max_positions = 1
    spec = make_broker_spec()
    policy = make_execution_policy()
    risk_cfg = SimpleNamespace(
        enabled=True,
        enable_nv=False,
        enable_dd=True,
        warn_dd=-0.05,
        danger_dd=-0.20,
        lock_dd=-0.30,
        nv_warn=0.9,
        nv_danger=0.8,
        nv_clear=0.5,
        nv_ratios=(1.0, 1.0, 1.0, 1.0),
        dd_ratios=(1.0, 0.5, 0.5, 0.5),
    )
    trade_days = pd.to_datetime(
        ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08"]
    )
    signal_df = pd.DataFrame(
        {
            "trade_date": [trade_days[0]],
            "stock_code": ["AAA.SZ"],
            "direction": ["buy"],
            "score": [1.0],
        }
    )
    price_frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["AAA.SZ"] * len(trade_days),
                "open": [10.0, 10.0, 8.0, 8.0, 10.0],
                "high": [10.0, 10.0, 8.0, 10.0, 10.0],
                "low": [10.0, 8.0, 8.0, 8.0, 10.0],
                "close": [10.0, 8.0, 8.0, 10.0, 10.0],
                "volume": [10000.0] * len(trade_days),
                "direction": ["buy", "", "", "", "sell"],
            }
        )
    }

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
        risk_cfg=risk_cfg,
    )

    out = result.merged_df
    reduced_day = out.loc[out["trade_date"].eq(trade_days[2])].iloc[0]
    recovery_day = out.loc[out["trade_date"].eq(trade_days[3])].iloc[0]
    assert float(reduced_day["final_position_ratio"]) == pytest.approx(0.5)
    assert float(recovery_day["net_value_raw"]) == pytest.approx(1.0)
    assert float(recovery_day["net_value"]) == pytest.approx(1.0)
    assert float(recovery_day["cash"]) + float(recovery_day["position_value"]) == pytest.approx(
        float(recovery_day["equity"])
    )
    assert result.risk_fills_df.empty
