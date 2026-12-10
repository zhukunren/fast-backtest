from __future__ import annotations

import pandas as pd
import pytest

from backtest.broker.slot_risk_fills import build_slot_broker_risk_fill_result
from backtest.slot_broker import build_slot_broker_orders_and_fills, build_slot_broker_risk_fills
from tests_support.slot_broker import RISK_FILL_COLUMNS
from tests_support.slot_broker import cost_config as _cost_config
from tests_support.slot_broker import raw_frame as _raw_frame
from tests_support.slot_broker import risk_frame as _risk_frame
from tests_support.slot_broker import strategy_buy_fill as _strategy_buy_fill

pytestmark = pytest.mark.unit


def test_fills_only_orders_keep_account_balances_unknown() -> None:
    fills = _strategy_buy_fill(trade_date="2024-01-02", qty=100, cash_delta=-1000.0).assign(
        stock_name="ABC",
        price=10.0,
        exec_price_type="open",
        note="",
        cash_before=1000.0,
        cash_after=0.0,
        shares_before=0,
        shares_after=100,
    )
    orders, recorded_fills = build_slot_broker_orders_and_fills(slot_orders=None, slot_fills={"slot_1": fills})

    assert orders["order_id"].tolist() == recorded_fills["order_id"].tolist() == ["order_1"]
    assert orders.loc[0, ["status", "requested_qty", "filled_qty", "remaining_qty"]].tolist() == ["filled", 100, 100, 0]
    balances = ["cash_before", "cash_after", "shares_before", "shares_after"]
    assert orders[balances].isna().all().all()
    pd.testing.assert_frame_equal(recorded_fills[balances], fills[balances])


def test_strategy_fill_precedes_risk_reduction_then_position_recovers() -> None:
    dates = ["2024-01-02", "2024-01-03"]
    result = build_slot_broker_risk_fill_result(
        raw_processed_dfs={"slot_1": _raw_frame(dates, shares=[100, 100], closes=[10.0, 8.0])},
        risk_processed_dfs={
            "slot_1": _risk_frame(
                dates, raw_ratios=[1.0, 0.5], effective_ratios=[0.5, 1.0], risk_states=["REDUCE_50", "NORMAL"]
            )
        },
        strategy_fills_dfs={"slot_1": _strategy_buy_fill(trade_date="2024-01-02", qty=100, cash_delta=-1000.0)},
        initial_slot_capital=1000.0,
        lot_size=1,
        allow_partial_fill=True,
        cost_cfg=_cost_config(),
        starting_order_index=7,
    )
    fills = result.fills_df

    assert fills.columns.tolist() == RISK_FILL_COLUMNS
    assert fills[["order_id", "slot_id", "trade_date", "side", "qty"]].to_dict("records") == [
        {"order_id": "risk_7", "slot_id": "slot_1", "trade_date": "2024-01-02", "side": "sell", "qty": 50},
        {"order_id": "risk_8", "slot_id": "slot_1", "trade_date": "2024-01-03", "side": "buy", "qty": 50},
    ]
    assert fills["risk_reason"].tolist() == ["净值风控触发", "风控恢复"]
    assert fills["risk_reason"].value_counts(sort=False).to_dict() == {"净值风控触发": 1, "风控恢复": 1}
    assert fills["note"].tolist() == [
        "净值风控触发；风控调仓 槽位仓位 1.0000 -> 0.5000；净值风控 REDUCE_50",
        "风控恢复；风控调仓 槽位仓位 0.5000 -> 1.0000；净值风控 NORMAL",
    ]
    assert fills["before_ratio"].tolist() == pytest.approx([1.0, 0.5])
    assert fills["after_ratio"].tolist() == pytest.approx([0.5, 1.0])
    assert fills["source"].tolist() == ["risk", "risk"]
    assert fills["exec_price_type"].tolist() == ["close", "close"]

    assert fills["cash_before"].tolist() == pytest.approx([0.0, 500.0])
    assert fills["cash_delta"].tolist() == pytest.approx([500.0, -400.0])
    assert fills["cash_after"].tolist() == pytest.approx([500.0, 100.0])
    assert fills["shares_before"].tolist() == [100, 50]
    assert fills["shares_after"].tolist() == [50, 100]
    assert fills.iloc[1]["cash_before"] == pytest.approx(fills.iloc[0]["cash_after"])
    assert fills.iloc[1]["shares_before"] == fills.iloc[0]["shares_after"]
    for row in fills.itertuples(index=False):
        assert row.cash_after == pytest.approx(row.cash_before + row.cash_delta)
        share_delta = row.qty if row.side == "buy" else -row.qty
        assert row.shares_after == row.shares_before + share_delta
    accounting = result.daily_accounting_by_slot["slot_1"]
    assert accounting["shares"].tolist() == [50, 100]
    assert accounting["cash"].tolist() == pytest.approx([500.0, 100.0])
    assert accounting["position_value_abs"].tolist() == pytest.approx([500.0, 800.0])
    assert accounting["equity"].tolist() == pytest.approx([1000.0, 900.0])
    assert (accounting["cash"] + accounting["position_value_abs"]).tolist() == pytest.approx(
        accounting["equity"].tolist()
    )


def test_partial_fill_rounds_to_lot_and_sorts_slots_stably() -> None:
    trade_date = "2024-01-02"
    raw = _raw_frame([trade_date], shares=[1000], closes=[10.0])
    risk = _risk_frame([trade_date], raw_ratios=[1.0], effective_ratios=[1.0])

    fills = build_slot_broker_risk_fills(
        raw_processed_dfs={"slot_b": raw.copy(), "Slot_A": raw.copy()},
        risk_processed_dfs={"slot_b": risk.copy(), "Slot_A": risk.copy()},
        strategy_fills_dfs={},
        initial_slot_capital=5500.0,
        lot_size=100,
        allow_partial_fill=True,
        cost_cfg=_cost_config(),
        starting_order_index=9,
    )

    assert fills["slot_id"].tolist() == ["Slot_A", "slot_b"]
    assert fills["order_id"].tolist() == ["risk_9", "risk_10"]
    assert fills["side"].tolist() == ["buy", "buy"]
    assert fills["qty"].tolist() == [500, 500]
    assert (fills["qty"] % 100 == 0).all()
    assert fills["cash_before"].tolist() == pytest.approx([5500.0, 5500.0])
    assert fills["cash_after"].tolist() == pytest.approx([500.0, 500.0])
    assert fills["shares_before"].tolist() == [0, 0]
    assert fills["shares_after"].tolist() == [500, 500]
    assert fills["risk_reason"].value_counts(sort=False).to_dict() == {"风控调仓": 2}


def test_without_partial_fill_executes_full_equity_based_risk_target() -> None:
    trade_date = "2024-01-02"
    fills = build_slot_broker_risk_fills(
        raw_processed_dfs={"slot_1": _raw_frame([trade_date], shares=[1000], closes=[10.0])},
        risk_processed_dfs={"slot_1": _risk_frame([trade_date], raw_ratios=[1.0], effective_ratios=[1.0])},
        strategy_fills_dfs={},
        initial_slot_capital=5500.0,
        lot_size=100,
        allow_partial_fill=False,
        cost_cfg=_cost_config(),
    )

    assert fills["side"].tolist() == ["buy"]
    assert fills["qty"].tolist() == [500]
    assert fills["cash_after"].tolist() == pytest.approx([500.0])


def test_risk_sell_reports_fees_and_slippage_without_double_counting() -> None:
    trade_date = "2024-01-02"
    result = build_slot_broker_risk_fill_result(
        raw_processed_dfs={"slot_1": _raw_frame([trade_date], shares=[100], closes=[10.0])},
        risk_processed_dfs={
            "slot_1": _risk_frame(
                [trade_date], raw_ratios=[1.0], effective_ratios=[0.5], risk_states=["REDUCE_50"], dd_states=["DANGER"]
            )
        },
        strategy_fills_dfs={"slot_1": _strategy_buy_fill(trade_date=trade_date, qty=100, cash_delta=-1000.0)},
        initial_slot_capital=1000.0,
        lot_size=1,
        allow_partial_fill=True,
        cost_cfg=_cost_config(enable=True, commission_rate=0.01, stamp_duty_rate=0.02, slippage_bps=100.0),
    )
    fills = result.fills_df

    assert len(fills) == 1
    row = fills.iloc[0]
    assert row["risk_reason"] == "净值/回撤风控触发"
    assert row["note"] == ("净值/回撤风控触发；风控调仓 槽位仓位 1.0000 -> 0.5000；净值风控 REDUCE_50；回撤风控 DANGER")
    assert row["price"] == pytest.approx(9.9)
    assert row["commission"] == pytest.approx(4.95)
    assert row["stamp_tax"] == pytest.approx(9.9)
    assert row["slippage_cost"] == pytest.approx(5.0)
    assert row["total_cost"] == pytest.approx(14.85)
    assert row["cash_before"] == pytest.approx(0.0)
    assert row["cash_delta"] == pytest.approx(480.15)
    assert row["cash_after"] == pytest.approx(480.15)
    assert row["shares_before"] == 100
    assert row["shares_after"] == 50
    assert row["cash_after"] == pytest.approx(row["cash_before"] + row["cash_delta"])
    accounting = result.daily_accounting_by_slot["slot_1"].iloc[0]
    assert accounting["cash"] == pytest.approx(row["cash_after"])
    assert accounting["shares"] == 50
    assert accounting["position_value_abs"] == pytest.approx(500.0)
    assert accounting["equity"] == pytest.approx(980.15)
    assert accounting["net_value"] == pytest.approx(0.98015)
    assert accounting["cash"] + accounting["position_value_abs"] == pytest.approx(accounting["equity"])
    assert accounting["risk_commission"] == pytest.approx(row["commission"])
    assert accounting["risk_stamp_tax"] == pytest.approx(row["stamp_tax"])
    assert accounting["risk_slippage_cost"] == pytest.approx(row["slippage_cost"])
    assert accounting["risk_fee_cost"] == pytest.approx(row["total_cost"])
    assert accounting["risk_total_cost"] == pytest.approx(19.85)


def test_partial_strategy_exit_recomputes_minimum_commission() -> None:
    dates = ["2024-01-02", "2024-01-03"]
    strategy_fills = pd.DataFrame(
        [
            {
                "_slot_event_seq": 1,
                "trade_date": dates[0],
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
            },
            {
                "_slot_event_seq": 2,
                "trade_date": dates[1],
                "stock_code": "AAA.SZ",
                "side": "sell",
                "qty": 100,
                "price": 10.0,
                "commission": 5.0,
                "stamp_tax": 0.0,
                "slippage_cost": 0.0,
                "total_cost": 5.0,
                "cash_delta": 995.0,
                "source": "strategy",
            },
        ]
    )
    cost_cfg = _cost_config(enable=True, commission_rate=0.0, min_commission=5.0, include_buy_commission=False)

    result = build_slot_broker_risk_fill_result(
        raw_processed_dfs={"slot_1": _raw_frame(dates, shares=[100, 0], closes=[10.0, 10.0])},
        risk_processed_dfs={
            "slot_1": _risk_frame(
                dates, raw_ratios=[1.0, 0.0], effective_ratios=[0.5, 0.0], risk_states=["REDUCE_50", "REDUCE_50"]
            )
        },
        strategy_fills_dfs={"slot_1": strategy_fills},
        initial_slot_capital=1000.0,
        lot_size=1,
        allow_partial_fill=True,
        cost_cfg=cost_cfg,
        strategy_cost_cfg=cost_cfg,
    )

    accounting = result.daily_accounting_by_slot["slot_1"]
    assert result.fills_df["side"].tolist() == ["sell"]
    assert accounting["shares"].tolist() == [50, 0]
    assert accounting["cash"].tolist() == pytest.approx([495.0, 990.0])
    assert accounting["strategy_total_cost"].tolist() == pytest.approx([0.0, 5.0])
    assert accounting["equity"].tolist() == pytest.approx([995.0, 990.0])
