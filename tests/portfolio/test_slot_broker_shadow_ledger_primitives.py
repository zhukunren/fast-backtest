from __future__ import annotations

import pandas as pd
import pytest

from backtest.broker.slot_risk_primitives import (
    build_risk_day_context,
    build_slot_snapshot_by_date,
    normalize_strategy_slot_fills,
    trade_price,
    valuation_price,
)
from backtest.risk.execution import append_risk_fill
from backtest.risk.fill_metadata import new_risk_row
from core.exceptions import DataValidationError
from tests_support.slot_broker import cost_config as _cost_config
from tests_support.slot_broker import primitive_day as _primitive_day
from tests_support.slot_broker import primitive_state as _primitive_state

pytestmark = pytest.mark.unit


def test_slot_primitives_normalize_strategy_fills_by_date_and_event() -> None:
    frame = pd.DataFrame(
        [
            {
                "trade_date": "2024-01-03",
                "stock_code": " BBB.SZ ",
                "side": "BUY",
                "qty": "2",
                "_slot_event_seq": 2,
                "source": "strategy",
            },
            {
                "trade_date": "2024-01-02",
                "stock_code": "AAA.SZ",
                "side": "sell",
                "qty": 1,
                "_slot_event_seq": 1,
                "source": "strategy",
            },
            {
                "trade_date": "2024-01-02",
                "stock_code": "AAA.SZ",
                "side": "buy",
                "qty": 1,
                "_slot_event_seq": 2,
                "source": "risk",
            },
        ]
    )
    grouped = normalize_strategy_slot_fills(frame)
    assert list(grouped) == [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")]
    assert [row["side"] for row in grouped[pd.Timestamp("2024-01-02")]] == ["sell"]
    assert grouped[pd.Timestamp("2024-01-03")][0]["stock_code"] == "BBB.SZ"


def test_slot_primitives_normalize_empty_and_missing_inputs() -> None:
    assert normalize_strategy_slot_fills(None) == {}
    assert normalize_strategy_slot_fills(pd.DataFrame()) == {}
    assert normalize_strategy_slot_fills(pd.DataFrame({"trade_date": []})) == {}


@pytest.mark.parametrize(
    ("volume", "expected_trade_price"), [(None, 10.0), (1000.0, 10.0), (0.0, 0.0), (-1.0, 0.0), (float("nan"), 10.0)]
)
def test_slot_snapshot_marks_only_current_valid_quotes(volume: float | None, expected_trade_price: float) -> None:
    frame = pd.DataFrame(
        {
            "trade_date": ["2024-01-03"],
            "stock_code": ["AAA.SZ"],
            "shares": [10],
            "close": [10.0],
            "mark_price": [11.0],
            "volume": [volume],
        }
    )
    snapshot = build_slot_snapshot_by_date(frame)
    item = snapshot[pd.Timestamp("2024-01-03")]["AAA.SZ"]
    assert item["mark_price"] == pytest.approx(11.0)
    assert item.get("trade_price", item["close"]) == pytest.approx(expected_trade_price)


def test_slot_snapshot_rejects_non_positive_shares_without_position() -> None:
    frame = pd.DataFrame(
        {
            "trade_date": ["2024-01-03", "2024-01-04"],
            "stock_code": ["AAA.SZ", "BBB.SZ"],
            "shares": [0, -1],
            "close": [10.0, 20.0],
        }
    )
    snapshot = build_slot_snapshot_by_date(frame)
    assert snapshot[pd.Timestamp("2024-01-03")] == {}
    assert snapshot[pd.Timestamp("2024-01-04")] == {}


def test_slot_snapshot_uses_previous_close_when_pre_close_is_missing() -> None:
    frame = pd.DataFrame(
        {
            "trade_date": ["2024-01-02", "2024-01-03"],
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "shares": [10, 10],
            "close": [10.0, 11.0],
            "pre_close": [None, None],
        }
    )
    snapshot = build_slot_snapshot_by_date(frame)
    assert snapshot[pd.Timestamp("2024-01-03")]["AAA.SZ"]["pre_close"] == pytest.approx(10.0)


@pytest.mark.parametrize("strict", [False, True])
def test_flat_row_seeds_only_its_own_previous_close_and_equal_date_uses_last_observation(strict):
    from backtest.slot_broker import _build_slot_snapshot_by_date

    frame = pd.DataFrame(
        {
            "trade_date": ["2024-01-03", "2024-01-02", "2024-01-03", "2024-01-04"],
            "stock_code": ["BBB.SZ", "AAA.SZ", "AAA.SZ", "BBB.SZ"],
            "shares": [2, 0, 3, 1],
            "close": [20.0, 9.0, 10.0, 21.0],
            "pre_close": [None, None, None, None],
            "mark_price": [20.0, 9.0, 11.0, 21.0],
            "current_quote_valid": [True, True, False, True],
        }
    )
    original = frame.copy(deep=True)
    snapshots = build_slot_snapshot_by_date(frame, require_pre_close=strict)
    day = snapshots[pd.Timestamp("2024-01-03")]
    assert list(day) == ["AAA.SZ"]
    assert day["AAA.SZ"]["pre_close"] == (None if strict else 9.0)
    assert day["AAA.SZ"]["mark_price"] == 11.0 and day["AAA.SZ"]["trade_price"] == 0.0
    assert snapshots[pd.Timestamp("2024-01-04")]["BBB.SZ"]["pre_close"] == (None if strict else 20.0)
    pd.testing.assert_frame_equal(frame, original)
    if not strict:
        assert _build_slot_snapshot_by_date(frame) == snapshots


def test_slot_day_context_builds_reason_and_state_note() -> None:
    row = pd.Series(
        {
            "trade_date": "2024-01-03",
            "utilization_rate": 1.0,
            "effective_position_ratio": 0.5,
            "risk_state": "REDUCE_50",
            "dd_state": "NORMAL",
        }
    )
    day = build_risk_day_context(slot_id="slot_2", row=row, raw_positions={}, raw_util_col="utilization_rate")
    assert day.slot_id == "slot_2"
    assert day.trade_date_text == "2024-01-03"
    assert day.raw_ratio == pytest.approx(1.0)
    assert day.effective_ratio == pytest.approx(0.5)
    assert "净值风控" in day.note
    assert day.risk_reason


def test_slot_primitives_value_and_trade_price_have_distinct_fallbacks() -> None:
    day = _primitive_day(positions={"AAA.SZ": {"qty": 10, "mark_price": 12.0, "trade_price": 0.0}})
    state = _primitive_state(qty={"AAA.SZ": 10})
    assert valuation_price(state, day, "AAA.SZ") == pytest.approx(12.0)
    assert trade_price(day, "AAA.SZ") == 0.0
    state.last_prices["BBB.SZ"] = 9.0
    assert valuation_price(state, day, "BBB.SZ") == pytest.approx(9.0)
    assert trade_price(day, "BBB.SZ") == 0.0


def test_slot_execution_row_without_costs_is_cash_conserving() -> None:
    day = _primitive_day()
    state = _primitive_state()
    row = new_risk_row(state, day, code="AAA.SZ", side="buy", qty=10, price=10.0, cost_cfg=_cost_config(enable=False))
    assert row is not None
    assert row["cash_delta"] == pytest.approx(-100.0)
    assert row["total_cost"] == pytest.approx(0.0)
    assert row["shares_before"] == 0
    assert row["shares_after"] == 10


def test_slot_execution_row_applies_slippage_and_fee_components() -> None:
    day = _primitive_day()
    state = _primitive_state()
    row = new_risk_row(
        state,
        day,
        code="AAA.SZ",
        side="buy",
        qty=10,
        price=10.0,
        cost_cfg=_cost_config(enable=True, commission_rate=0.001, slippage_bps=10.0),
    )
    assert row is not None
    assert row["price"] > 10.0
    assert row["commission"] >= 0.0
    assert row["total_cost"] >= row["commission"]
    assert row["cash_after"] < 1000.0


def test_slot_execution_row_rejects_invalid_price_and_quantity() -> None:
    day = _primitive_day()
    state = _primitive_state()
    assert new_risk_row(state, day, code="AAA.SZ", side="buy", qty=0, price=10.0, cost_cfg=None) is None
    assert new_risk_row(state, day, code="AAA.SZ", side="buy", qty=1, price=0.0, cost_cfg=None) is None
    assert new_risk_row(state, day, code="AAA.SZ", side="sell", qty=1, price=float("nan"), cost_cfg=None) is None


def test_slot_append_risk_fill_updates_cash_position_and_order_sequence() -> None:
    state = _primitive_state()
    fill = {"stock_code": "AAA.SZ", "side": "buy", "qty": 10, "cash_after": 900.0}
    append_risk_fill(state, fill)
    assert state.quantities == {"AAA.SZ": 10}
    assert state.cash == pytest.approx(900.0)
    assert state.rows == [fill]
    assert state.next_order_idx == 2


def test_slot_append_risk_fill_rejects_oversell() -> None:
    state = _primitive_state(qty={"AAA.SZ": 5})
    with pytest.raises(DataValidationError, match="超过"):
        append_risk_fill(state, {"stock_code": "AAA.SZ", "side": "sell", "qty": 6, "cash_after": 1000.0})


def test_slot_append_risk_fill_ignores_unknown_side() -> None:
    state = _primitive_state()
    fill = {"stock_code": "AAA.SZ", "side": "hold", "qty": 10, "cash_after": 900.0}
    append_risk_fill(state, fill)
    assert state.rows == []
    assert state.cash == pytest.approx(1000.0)
