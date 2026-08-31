from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

from backtest.slot_broker_risk_execution import (
    affordable_risk_buy_qty,
    buy_preserves_account_constraints,
)
from backtest.slot_broker_risk_fills import build_slot_broker_risk_fill_result
from backtest.slot_broker_risk_primitives import (
    constrained_risk_qty,
    overlay_snapshot_execution_quote,
    risk_trade_rejection,
)
from backtest.slot_broker_risk_planning import strategy_buy_guard
from trading.market_rules import limit_price
from tests_support.slot_broker import (
    cost_config as _cost_config,
    primitive_day as _primitive_day,
    primitive_state as _primitive_state,
    raw_frame as _raw_frame,
    risk_frame as _risk_frame,
    strategy_buy_fill as _strategy_buy_fill,
)


pytestmark = pytest.mark.unit


def _constraint(
    *,
    volume: bool = False,
    no_trade: bool = False,
    limit: bool = False,
    participation: float = 1.0,
):
    return SimpleNamespace(
        enable_volume_limit=volume,
        enable_no_trade_day=no_trade,
        enable_limit=limit,
        max_participation_rate=participation,
        limit_up_pct=0.098,
        limit_down_pct=0.098,
    )


def test_missing_strategy_exit_waits_for_a_current_quote() -> None:
    dates = ["2024-01-02", "2024-01-03"]
    result = build_slot_broker_risk_fill_result(
        raw_processed_dfs={
            "slot_1": _raw_frame(dates, shares=[100, 0], closes=[10.0, 10.0]),
        },
        risk_processed_dfs={
            "slot_1": _risk_frame(
                dates,
                raw_ratios=[1.0, 0.0],
                effective_ratios=[1.0, 0.0],
            ),
        },
        strategy_fills_dfs={
            "slot_1": _strategy_buy_fill(
                trade_date=dates[0],
                qty=100,
                cash_delta=-1000.0,
            ),
        },
        initial_slot_capital=1000.0,
        lot_size=1,
        allow_partial_fill=True,
        cost_cfg=_cost_config(),
    )

    assert result.fills_df.empty


def test_slot_risk_fills_wait_for_a_tradable_quote_after_stale_mark() -> None:
    dates = ["2024-01-02", "2024-01-03"]
    raw = _raw_frame(dates, shares=[100, 100], closes=[10.0, 10.0])
    raw["volume"] = [1000.0, 0.0]

    result = build_slot_broker_risk_fill_result(
        raw_processed_dfs={"slot_1": raw},
        risk_processed_dfs={
            "slot_1": _risk_frame(
                dates,
                raw_ratios=[1.0, 1.0],
                effective_ratios=[1.0, 0.5],
            ),
        },
        strategy_fills_dfs={
            "slot_1": _strategy_buy_fill(
                trade_date=dates[0],
                qty=100,
                cash_delta=-1000.0,
            ),
        },
        initial_slot_capital=1000.0,
        lot_size=1,
        allow_partial_fill=True,
        cost_cfg=_cost_config(),
    )

    assert result.fills_df.empty


def test_slot_risk_fills_obey_star_market_minimum_order_quantity() -> None:
    dates = ["2024-01-02", "2024-01-03"]
    result = build_slot_broker_risk_fill_result(
        raw_processed_dfs={
            "slot_1": _raw_frame(
                dates,
                shares=[250, 250],
                closes=[10.0, 10.0],
                stock_code="688001.SH",
            ),
        },
        risk_processed_dfs={
            "slot_1": _risk_frame(
                dates,
                raw_ratios=[1.0, 1.0],
                effective_ratios=[0.8, 1.0],
                risk_states=["REDUCE_20", "NORMAL"],
            ),
        },
        strategy_fills_dfs={
            "slot_1": pd.DataFrame(
                [
                    {
                        "_slot_event_seq": 1,
                        "trade_date": dates[0],
                        "stock_code": "688001.SH",
                        "side": "buy",
                        "qty": 250,
                        "price": 10.0,
                        "cash_delta": -2500.0,
                        "source": "strategy",
                    },
                ]
            ),
        },
        initial_slot_capital=2500.0,
        lot_size=100,
        allow_partial_fill=False,
        cost_cfg=_cost_config(),
    )

    assert result.fills_df["side"].tolist() == ["sell", "buy"]
    assert result.fills_df["qty"].tolist() == [200, 200]
    accounting = result.daily_accounting_by_slot["slot_1"]
    assert accounting["cash"].tolist() == pytest.approx([2000.0, 0.0])
    assert accounting["position_value_abs"].tolist() == pytest.approx([500.0, 2500.0])


def test_slot_risk_sell_waits_for_limit_down_then_retries() -> None:
    dates = ["2024-01-02", "2024-01-03", "2024-01-04"]
    locked_price = limit_price(10.0, 0.098, side="down")
    raw = _raw_frame(dates, shares=[100, 100, 100], closes=[10.0, locked_price, 9.5])
    raw["open"] = [10.0, locked_price, 9.5]
    raw["high"] = [10.1, locked_price, 9.6]
    raw["low"] = [9.9, locked_price, 9.4]
    raw["volume"] = [1_000.0, 1_000.0, 1_000.0]
    raw["pre_close"] = [9.9, 0.0, locked_price]
    constraints = type(
        "Constraints",
        (),
        {
            "enable_no_trade_day": True,
            "enable_limit": True,
            "limit_up_pct": 0.098,
            "limit_down_pct": 0.098,
            "enable_volume_limit": False,
            "max_participation_rate": 1.0,
        },
    )()

    result = build_slot_broker_risk_fill_result(
        raw_processed_dfs={"slot_1": raw},
        risk_processed_dfs={
            "slot_1": _risk_frame(
                dates,
                raw_ratios=[1.0, 1.0, 1.0],
                effective_ratios=[1.0, 0.5, 0.5],
                risk_states=["NORMAL", "REDUCE_50", "REDUCE_50"],
            )
        },
        strategy_fills_dfs={
            "slot_1": _strategy_buy_fill(
                trade_date=dates[0],
                qty=100,
                cash_delta=-1000.0,
            )
        },
        initial_slot_capital=1000.0,
        lot_size=1,
        allow_partial_fill=True,
        cost_cfg=_cost_config(),
        trade_constraints=constraints,
    )

    assert result.fills_df["trade_date"].tolist() == [dates[2]]
    assert result.fills_df["side"].tolist() == ["sell"]
    assert result.fills_df["qty"].tolist() == [50]


def test_slot_risk_uses_quote_resolver_to_block_first_seen_limit_up_buy() -> None:
    dates = ["2024-01-02", "2024-01-03", "2024-01-04"]
    raw = _raw_frame(dates, shares=[100, 100, 100], closes=[10.0, 10.98, 11.0])
    constraints = type(
        "Constraints",
        (),
        {
            "enable_no_trade_day": True,
            "enable_limit": True,
            "limit_up_pct": 0.098,
            "limit_down_pct": 0.098,
            "enable_volume_limit": False,
            "max_participation_rate": 1.0,
        },
    )()

    def quote_resolver(stock_code: str, trade_date: str):
        assert stock_code == "AAA.SZ"
        if trade_date == dates[0]:
            return type(
                "Quote",
                (),
                {
                    "open": 10.0,
                    "high": 10.1,
                    "low": 9.9,
                    "close": 10.0,
                    "previous_close": 9.9,
                    "volume": 1_000.0,
                    "stock_name": "",
                    "tradable": True,
                },
            )()
        if trade_date == dates[1]:
            return type(
                "Quote",
                (),
                {
                    "open": 10.98,
                    "high": 10.98,
                    "low": 10.98,
                    "close": 10.98,
                    "previous_close": 10.0,
                    "volume": 1_000.0,
                    "stock_name": "",
                    "tradable": True,
                },
            )()
        return type(
            "Quote",
            (),
            {
                "open": 11.0,
                "high": 11.1,
                "low": 10.9,
                "close": 11.0,
                "previous_close": 10.98,
                "volume": 1_000.0,
                "stock_name": "",
                "tradable": True,
            },
        )()

    result = build_slot_broker_risk_fill_result(
        raw_processed_dfs={"slot_1": raw},
        risk_processed_dfs={
            "slot_1": _risk_frame(
                dates,
                raw_ratios=[1.0, 1.0, 1.0],
                effective_ratios=[0.5, 1.0, 1.0],
                risk_states=["REDUCE_50", "NORMAL", "NORMAL"],
            )
        },
        strategy_fills_dfs={
            "slot_1": _strategy_buy_fill(
                trade_date=dates[0],
                qty=100,
                cash_delta=-1000.0,
            )
        },
        initial_slot_capital=1000.0,
        lot_size=1,
        allow_partial_fill=True,
        cost_cfg=_cost_config(),
        trade_constraints=constraints,
        quote_resolver=quote_resolver,
    )

    assert result.fills_df["trade_date"].tolist() == [dates[0], dates[2]]
    assert result.fills_df["side"].tolist() == ["sell", "buy"]
    assert result.fills_df["qty"].tolist() == [50, 45]


@pytest.mark.parametrize(
    ("qty", "expected"),
    [
        (0, 0),
        (1, 1),
        (100, 100),
        (-5, 0),
    ],
)
def test_slot_volume_constraint_is_noop_without_enabled_constraint(qty: int, expected: int) -> None:
    day = _primitive_day()
    assert constrained_risk_qty(
        day,
        stock_code="AAA.SZ",
        side="buy",
        qty=qty,
        position_qty=None,
        lot_size=1,
        trade_constraints=None,
    ) == expected


def test_slot_volume_constraint_caps_participation_to_lot() -> None:
    day = _primitive_day(
        positions={"AAA.SZ": {"qty": 100, "close": 10.0, "trade_price": 10.0, "volume": 101.0}}
    )
    capped = constrained_risk_qty(
        day,
        stock_code="AAA.SZ",
        side="buy",
        qty=100,
        position_qty=None,
        lot_size=10,
        trade_constraints=_constraint(volume=True, participation=0.5),
    )
    assert capped == 50


def test_slot_risk_rejection_requires_execution_state_when_constraints_exist() -> None:
    day = _primitive_day(positions={"AAA.SZ": {"qty": 100, "close": 10.0, "trade_price": 10.0}})
    assert risk_trade_rejection(
        day,
        stock_code="AAA.SZ",
        side="sell",
        trade_constraints=_constraint(),
    ) == "missing_execution_state"


def test_slot_risk_rejection_detects_zero_volume_day() -> None:
    day = _primitive_day(
        positions={
            "AAA.SZ": {
                "qty": 100,
                "close": 10.0,
                "trade_price": 10.0,
                "open": 10.0,
                "high": 10.0,
                "low": 10.0,
                "volume": 0.0,
            }
        }
    )
    assert risk_trade_rejection(
        day,
        stock_code="AAA.SZ",
        side="buy",
        trade_constraints=_constraint(no_trade=True),
    ) == "no_trade_day"


def test_slot_quote_overlay_marks_missing_quote_untradable() -> None:
    raw = {
        pd.Timestamp("2024-01-03"): {
            "AAA.SZ": {"qty": 10, "close": 10.0, "mark_price": 10.0}
        }
    }
    overlay_snapshot_execution_quote(
        raw,
        quote_resolver=lambda _code, _date: None,
    )
    assert raw[pd.Timestamp("2024-01-03")]["AAA.SZ"]["trade_price"] == 0.0


def test_slot_quote_overlay_copies_execution_fields() -> None:
    quote = SimpleNamespace(
        open=10.0,
        high=10.5,
        low=9.5,
        volume=1000.0,
        previous_close=9.9,
        stock_name="Demo",
        close=10.2,
        tradable=True,
    )
    raw = {pd.Timestamp("2024-01-03"): {"AAA.SZ": {"qty": 10, "close": 10.0}}}
    overlay_snapshot_execution_quote(raw, quote_resolver=lambda _code, _date: quote)
    item = raw[pd.Timestamp("2024-01-03")]["AAA.SZ"]
    assert item["execution_close"] == pytest.approx(10.2)
    assert item["pre_close"] == pytest.approx(9.9)
    assert item["trade_price"] == pytest.approx(10.2)
    assert item["stock_name"] == "Demo"


def test_slot_buy_constraint_rejects_negative_cash_projection() -> None:
    day = _primitive_day(ratio=1.0)
    state = _primitive_state(cash=0.0)
    assert not buy_preserves_account_constraints(
        day,
        state,
        stock_code="AAA.SZ",
        qty=10,
        lot_size=1,
        cost_cfg=None,
    )


def test_slot_affordable_buy_qty_respects_cash_and_lot_size() -> None:
    day = _primitive_day(ratio=1.0)
    state = _primitive_state(cash=105.0)
    assert affordable_risk_buy_qty(
        day,
        state,
        stock_code="AAA.SZ",
        qty=20,
        price=10.0,
        lot_size=10,
        allow_partial_fill=True,
        cost_cfg=None,
    ) == 10


def test_slot_affordable_buy_qty_rejects_partial_lot_when_disabled() -> None:
    day = _primitive_day(ratio=1.0)
    state = _primitive_state(cash=105.0)
    assert affordable_risk_buy_qty(
        day,
        state,
        stock_code="AAA.SZ",
        qty=15,
        price=10.0,
        lot_size=10,
        allow_partial_fill=False,
        cost_cfg=None,
    ) == 0


def test_slot_strategy_guard_is_none_before_risk_reduction() -> None:
    state = _primitive_state()
    day = _primitive_day(ratio=0.5)
    assert strategy_buy_guard(state, day) is None


def test_slot_strategy_guard_rejects_over_cap_recovery_buy() -> None:
    state = _primitive_state(cash=0.0, qty={"AAA.SZ": 100})
    state.has_prior_risk_reduction = True
    day = _primitive_day(ratio=0.5)
    guard = strategy_buy_guard(state, day)
    assert guard is not None
    assert guard({"stock_code": "AAA.SZ", "price": 10.0}, 100, -1000.0) == "risk_position_cap"
