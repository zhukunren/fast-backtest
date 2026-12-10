from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

from backtest.broker.risk_fills import build_synthetic_risk_fill_result
from backtest.broker.risk_portfolio_overlay import project_strategy_orders
from backtest.ledger_contracts import validate_risk_event_links


def _risk_frame(
    dates: list[pd.Timestamp],
    *,
    effective_ratios: list[float],
    risk_states: list[str],
    dd_states: list[str] | None = None,
) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": dates,
            "utilization_rate_raw": [1.0] * len(dates),
            "effective_position_ratio": effective_ratios,
            "risk_state": risk_states,
            "dd_state": dd_states or ["NORMAL"] * len(dates),
        }
    )


def _snapshots(dates: list[pd.Timestamp], *, current_quote_valid: bool = True):
    return [
        {
            "trade_date": date,
            "positions": [
                {"stock_code": "AAA.SZ", "qty": 100, "close": 10.0, "current_quote_valid": current_quote_valid}
            ],
        }
        for date in dates
    ]


def _strategy_buy(date: pd.Timestamp) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "order_id": "order_1",
                "trade_date": date,
                "stock_code": "AAA.SZ",
                "side": "buy",
                "qty": 100,
                "price": 10.0,
                "commission": 0.0,
                "stamp_tax": 0.0,
                "slippage_cost": 0.0,
                "total_cost": 0.0,
                "cash_delta": -1000.0,
                "source": "strategy",
            }
        ]
    )


def _constraints(**overrides: object) -> SimpleNamespace:
    values = {
        "enable_no_trade_day": False,
        "enable_limit": False,
        "limit_up_pct": 0.098,
        "limit_down_pct": 0.098,
        "enable_volume_limit": False,
        "max_participation_rate": 1.0,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _costs() -> SimpleNamespace:
    return SimpleNamespace(
        enable=False,
        commission_rate=0.0,
        min_commission=0.0,
        stamp_duty_rate=0.0,
        slippage_bps=0.0,
        include_buy_commission=True,
        include_sell_commission=True,
    )


def test_risk_reduce_and_recovery_are_explicit_and_accounted_once() -> None:
    dates = list(pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]))
    result = build_synthetic_risk_fill_result(
        df_out=_risk_frame(dates, effective_ratios=[1.0, 0.5, 1.0], risk_states=["NORMAL", "REDUCE_50", "NORMAL"]),
        fills_df=_strategy_buy(dates[0]),
        daily_position_snapshots=_snapshots(dates),
        initial_cash=1000.0,
        lot_size=1,
        allow_partial_fill=True,
        cost_cfg=None,
    )

    assert result.fills_df["side"].tolist() == ["sell", "buy"]
    assert result.fills_df["qty"].tolist() == [50, 50]
    events = result.risk_events_df
    assert events["event_type"].tolist() == ["state_transition", "reduce", "state_transition", "recover"]
    assert events["event_id"].tolist() == ["risk_event_1", "risk_event_2", "risk_event_3", "risk_event_4"]
    assert events["trade_date"].tolist() == [dates[1], dates[1], dates[2], dates[2]]
    assert events["before_ratio"].tolist() == [1.0, 1.0, 1.0, 1.0]
    assert events["after_ratio"].tolist() == [0.5, 0.5, 1.0, 1.0]
    assert events["requested_qty"].tolist() == events["filled_qty"].tolist() == [0, 50, 0, 50]
    assert events.loc[events["event_type"] == "reduce", "order_id"].notna().all()
    assert events.loc[events["event_type"] == "recover", "order_id"].notna().all()
    validate_risk_event_links(events.to_dict(orient="records"), result.fills_df.to_dict(orient="records"))
    for row in result.daily_accounting_df.itertuples(index=False):
        assert row.cash >= 0
        assert row.position_value >= 0
        assert row.equity == pytest.approx(row.cash + row.position_value)
    assert [int(snapshot["positions"][0]["qty"]) for snapshot in result.daily_position_snapshots] == [100, 50, 100]


def test_risk_constraint_rejection_is_event_without_risk_fill() -> None:
    dates = list(pd.to_datetime(["2024-01-02", "2024-01-03"]))
    snapshots = _snapshots(dates)
    snapshots[1]["positions"][0].update(
        {
            "open": 10.0,
            "high": 10.0,
            "low": 10.0,
            "execution_close": 10.0,
            "volume": 0.0,
            "pre_close": 10.0,
            "stock_name": "",
        }
    )
    result = build_synthetic_risk_fill_result(
        df_out=_risk_frame(dates, effective_ratios=[1.0, 0.5], risk_states=["NORMAL", "REDUCE_50"]),
        fills_df=_strategy_buy(dates[0]),
        daily_position_snapshots=snapshots,
        initial_cash=1000.0,
        lot_size=1,
        allow_partial_fill=True,
        cost_cfg=None,
        trade_constraints=_constraints(enable_no_trade_day=True),
    )

    assert result.fills_df.empty
    rejected = result.risk_events_df.loc[result.risk_events_df["event_type"].eq("reject")]
    assert rejected["reason"].tolist() == ["no_trade_day"]
    assert rejected["requested_qty"].tolist() == [50]
    accounting = result.daily_accounting_df.iloc[-1]
    assert accounting["cash"] == pytest.approx(0.0)
    assert accounting["position_value"] == pytest.approx(1000.0)
    assert accounting["equity"] == pytest.approx(1000.0)


def test_strategy_order_projection_matches_effective_risk_replay() -> None:
    orders = pd.DataFrame(
        [
            {
                "order_id": "order_1",
                "qty": 100,
                "requested_qty": 100,
                "filled_qty": 100,
                "remaining_qty": 0,
                "status": "filled",
                "reason": "",
            },
            {
                "order_id": "order_2",
                "qty": 100,
                "requested_qty": 100,
                "filled_qty": 100,
                "remaining_qty": 0,
                "status": "filled",
                "reason": "",
            },
        ]
    )
    effective_fills = pd.DataFrame([{"order_id": "order_1", "qty": 60}])
    risk_rejections = pd.DataFrame(
        [{"order_id": "order_2", "requested_qty": 100, "qty": 100, "reason": "risk_position_cap"}]
    )

    projected = project_strategy_orders(orders, effective_fills, risk_rejections)
    assert projected[["status", "filled_qty", "remaining_qty"]].to_dict("records") == [
        {"status": "filled", "filled_qty": 60, "remaining_qty": 40},
        {"status": "rejected", "filled_qty": 0, "remaining_qty": 100},
    ]
