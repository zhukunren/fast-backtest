from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

from backtest.slot_broker import build_slot_broker_risk_fills


pytestmark = pytest.mark.unit


RISK_FILL_COLUMNS = [
    "order_id",
    "slot_id",
    "trade_date",
    "stock_code",
    "stock_name",
    "side",
    "qty",
    "price",
    "commission",
    "stamp_tax",
    "slippage_cost",
    "total_cost",
    "cash_delta",
    "cash_before",
    "cash_after",
    "shares_before",
    "shares_after",
    "exec_price_type",
    "source",
    "note",
    "before_ratio",
    "after_ratio",
    "risk_reason",
    "risk_state",
    "dd_state",
]


def _cost_config(
    *,
    enable: bool = False,
    commission_rate: float = 0.0,
    stamp_duty_rate: float = 0.0,
    slippage_bps: float = 0.0,
) -> SimpleNamespace:
    return SimpleNamespace(
        enable=enable,
        commission_rate=commission_rate,
        min_commission=0.0,
        stamp_duty_rate=stamp_duty_rate,
        slippage_bps=slippage_bps,
        include_buy_commission=True,
        include_sell_commission=True,
    )


def _raw_frame(
    dates: list[str],
    *,
    shares: list[int],
    closes: list[float],
    stock_code: str = "AAA.SZ",
) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": pd.to_datetime(dates),
            "stock_code": [stock_code] * len(dates),
            "shares": shares,
            "close": closes,
        }
    )


def _risk_frame(
    dates: list[str],
    *,
    raw_ratios: list[float],
    effective_ratios: list[float],
    risk_states: list[str] | None = None,
    dd_states: list[str] | None = None,
) -> pd.DataFrame:
    row_count = len(dates)
    return pd.DataFrame(
        {
            "trade_date": pd.to_datetime(dates),
            "utilization_rate_raw": raw_ratios,
            "effective_position_ratio": effective_ratios,
            "risk_state": risk_states if risk_states is not None else [""] * row_count,
            "dd_state": dd_states if dd_states is not None else [""] * row_count,
        }
    )


def _strategy_buy_fill(*, trade_date: str, qty: int, cash_delta: float) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "_slot_event_seq": 1,
                "trade_date": trade_date,
                "stock_code": "AAA.SZ",
                "side": "buy",
                "qty": qty,
                "cash_delta": cash_delta,
                "source": "strategy",
            }
        ]
    )


def test_strategy_fill_precedes_risk_reduction_then_position_recovers() -> None:
    dates = ["2024-01-02", "2024-01-03"]
    fills = build_slot_broker_risk_fills(
        raw_processed_dfs={
            "slot_1": _raw_frame(dates, shares=[100, 100], closes=[10.0, 8.0]),
        },
        risk_processed_dfs={
            "slot_1": _risk_frame(
                dates,
                raw_ratios=[1.0, 0.5],
                effective_ratios=[0.5, 1.0],
                risk_states=["REDUCE_50", "NORMAL"],
            ),
        },
        strategy_fills_dfs={
            "slot_1": _strategy_buy_fill(
                trade_date="2024-01-02",
                qty=100,
                cash_delta=-1000.0,
            ),
        },
        initial_slot_capital=1000.0,
        lot_size=1,
        allow_partial_fill=True,
        cost_cfg=_cost_config(),
        starting_order_index=7,
    )

    assert fills.columns.tolist() == RISK_FILL_COLUMNS
    assert fills[["order_id", "slot_id", "trade_date", "side", "qty"]].to_dict("records") == [
        {
            "order_id": "risk_7",
            "slot_id": "slot_1",
            "trade_date": "2024-01-02",
            "side": "sell",
            "qty": 50,
        },
        {
            "order_id": "risk_8",
            "slot_id": "slot_1",
            "trade_date": "2024-01-03",
            "side": "buy",
            "qty": 50,
        },
    ]
    assert fills["risk_reason"].tolist() == ["净值风控触发", "风控恢复"]
    assert fills["risk_reason"].value_counts(sort=False).to_dict() == {
        "净值风控触发": 1,
        "风控恢复": 1,
    }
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


def test_insufficient_cash_without_partial_fill_produces_no_risk_fill() -> None:
    trade_date = "2024-01-02"
    fills = build_slot_broker_risk_fills(
        raw_processed_dfs={
            "slot_1": _raw_frame([trade_date], shares=[1000], closes=[10.0]),
        },
        risk_processed_dfs={
            "slot_1": _risk_frame([trade_date], raw_ratios=[1.0], effective_ratios=[1.0]),
        },
        strategy_fills_dfs={},
        initial_slot_capital=5500.0,
        lot_size=100,
        allow_partial_fill=False,
        cost_cfg=_cost_config(),
    )

    assert fills.empty


def test_risk_sell_reports_fees_and_slippage_without_double_counting() -> None:
    trade_date = "2024-01-02"
    fills = build_slot_broker_risk_fills(
        raw_processed_dfs={
            "slot_1": _raw_frame([trade_date], shares=[100], closes=[10.0]),
        },
        risk_processed_dfs={
            "slot_1": _risk_frame(
                [trade_date],
                raw_ratios=[1.0],
                effective_ratios=[0.5],
                risk_states=["REDUCE_50"],
                dd_states=["DANGER"],
            ),
        },
        strategy_fills_dfs={
            "slot_1": _strategy_buy_fill(
                trade_date=trade_date,
                qty=100,
                cash_delta=-1000.0,
            ),
        },
        initial_slot_capital=1000.0,
        lot_size=1,
        allow_partial_fill=True,
        cost_cfg=_cost_config(
            enable=True,
            commission_rate=0.01,
            stamp_duty_rate=0.02,
            slippage_bps=100.0,
        ),
    )

    assert len(fills) == 1
    row = fills.iloc[0]
    assert row["risk_reason"] == "净值/回撤风控触发"
    assert row["note"] == (
        "净值/回撤风控触发；风控调仓 槽位仓位 1.0000 -> 0.5000；"
        "净值风控 REDUCE_50；回撤风控 DANGER"
    )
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
