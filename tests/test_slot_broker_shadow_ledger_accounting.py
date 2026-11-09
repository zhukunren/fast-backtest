from __future__ import annotations

import pandas as pd
import pytest

from backtest.risk_execution import adjust_targets_for_sell_costs, position_ratio_tolerance, project_post_sell_account
from backtest.slot_broker_risk_execution import build_risk_fill_row
from backtest.slot_broker_risk_fills import _desired_quantities, build_slot_broker_risk_fill_result
from backtest.slot_broker_risk_primitives import trade_price, valuation_price
from core.exceptions import DataValidationError
from tests_support.slot_broker import cost_config as _cost_config
from tests_support.slot_broker import primitive_day as _primitive_day
from tests_support.slot_broker import primitive_state as _primitive_state
from tests_support.slot_broker import raw_frame as _raw_frame
from tests_support.slot_broker import risk_frame as _risk_frame
from tests_support.slot_broker import strategy_buy_fill as _strategy_buy_fill

pytestmark = pytest.mark.unit


def test_slot_shadow_ledger_honors_disabled_transaction_costs() -> None:
    dates = ["2024-01-02", "2024-01-03"]
    disabled_cost_cfg = _cost_config(
        enable=False, commission_rate=0.01, min_commission=5.0, stamp_duty_rate=0.01, slippage_bps=100.0
    )
    strategy_fills = pd.DataFrame(
        [
            {
                "_slot_event_seq": 1,
                "trade_date": dates[0],
                "stock_code": "AAA.SZ",
                "side": "buy",
                "qty": 100,
                "price": 10.0,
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
                "cash_delta": 1000.0,
                "source": "strategy",
            },
        ]
    )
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
        cost_cfg=disabled_cost_cfg,
        strategy_cost_cfg=disabled_cost_cfg,
    )

    risk_fill = result.fills_df.iloc[0]
    events = result.risk_events_df
    assert events["event_id"].tolist() == ["risk_event_slot_1_1", "risk_event_slot_1_2"]
    assert events["event_type"].tolist() == ["state_transition", "reduce"]
    assert events["trade_date"].tolist() == [pd.Timestamp(dates[0]), pd.Timestamp(dates[0])]
    assert events["before_ratio"].tolist() == [1.0, 1.0]
    assert events["after_ratio"].tolist() == [0.5, 0.5]
    assert events.iloc[1]["order_id"] == risk_fill["order_id"]
    accounting = result.daily_accounting_by_slot["slot_1"]
    assert float(risk_fill["price"]) == pytest.approx(10.0)
    assert float(risk_fill["commission"]) == 0.0
    assert float(risk_fill["stamp_tax"]) == 0.0
    assert float(risk_fill["slippage_cost"]) == 0.0
    assert accounting["cash"].tolist() == pytest.approx([500.0, 1000.0])
    assert accounting["strategy_total_cost"].tolist() == [0.0, 0.0]
    assert accounting["equity"].tolist() == pytest.approx([1000.0, 1000.0])


def test_slot_shadow_ledger_uses_cash_mark_for_open_buy_without_close() -> None:
    """A carried mark values an open fill but cannot authorize a risk trade."""
    dates = ["2024-01-02", "2024-01-03"]
    raw = _raw_frame(dates, shares=[0, 5], closes=[10.0, float("nan")])
    raw["open"] = [10.0, 20.0]
    # This is the exact valuation-only field produced by cash accounting:
    # D1 has no close, so it keeps D0's valid closing mark.
    raw["mark_price"] = [10.0, 10.0]
    strategy_fills = pd.DataFrame(
        [
            {
                "_slot_event_seq": 1,
                "trade_date": dates[1],
                "stock_code": "AAA.SZ",
                "side": "buy",
                "qty": 5,
                "price": 20.0,
                "cash_delta": -100.0,
                "source": "strategy",
            }
        ]
    )

    result = build_slot_broker_risk_fill_result(
        raw_processed_dfs={"slot_1": raw},
        risk_processed_dfs={"slot_1": _risk_frame(dates, raw_ratios=[0.0, 1.0], effective_ratios=[0.0, 1.0])},
        strategy_fills_dfs={"slot_1": strategy_fills},
        initial_slot_capital=100.0,
        lot_size=1,
        allow_partial_fill=True,
        cost_cfg=_cost_config(),
    )

    accounting = result.daily_accounting_by_slot["slot_1"]
    assert result.fills_df.empty
    for column in ("risk_commission", "risk_stamp_tax", "risk_slippage_cost", "risk_fee_cost", "risk_total_cost"):
        assert str(accounting[column].dtype) == "float64"
        assert accounting[column].tolist() == [0.0, 0.0]
    assert accounting["position_value_abs"].tolist() == pytest.approx([0.0, 50.0])
    assert accounting["equity"].tolist() == pytest.approx([100.0, 50.0])


@pytest.mark.parametrize("cash_delta", [float("nan"), float("inf"), -float("inf")])
def test_slot_shadow_ledger_rejects_non_finite_strategy_cash_delta(cash_delta: float) -> None:
    dates = ["2024-01-02"]
    with pytest.raises(DataValidationError, match="cash_delta"):
        build_slot_broker_risk_fill_result(
            raw_processed_dfs={"slot_1": _raw_frame(dates, shares=[100], closes=[10.0])},
            risk_processed_dfs={"slot_1": _risk_frame(dates, raw_ratios=[1.0], effective_ratios=[1.0])},
            strategy_fills_dfs={"slot_1": _strategy_buy_fill(trade_date=dates[0], qty=100, cash_delta=cash_delta)},
            initial_slot_capital=1000.0,
            lot_size=1,
            allow_partial_fill=True,
            cost_cfg=_cost_config(),
        )


def test_empty_day_then_rotation_replays_strategy_fills_without_residual_position() -> None:
    dates = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"])
    raw = pd.DataFrame(
        {
            "trade_date": dates,
            "stock_code": ["AAA.SZ", "AAA.SZ", "BBB.SZ"],
            "shares": [100, 0, 50],
            "close": [10.0, 11.0, 20.0],
        }
    )
    risk = _risk_frame(
        [str(value.date()) for value in dates], raw_ratios=[1.0, 0.0, 1.0], effective_ratios=[1.0, 0.0, 1.0]
    )
    strategy_fills = pd.DataFrame(
        [
            {
                "_slot_event_seq": 1,
                "trade_date": dates[0],
                "stock_code": "AAA.SZ",
                "side": "buy",
                "qty": 100,
                "price": 10.0,
                "cash_delta": -1000.0,
                "source": "strategy",
            },
            {
                "_slot_event_seq": 2,
                "trade_date": dates[1],
                "stock_code": "AAA.SZ",
                "side": "sell",
                "qty": 100,
                "price": 11.0,
                "cash_delta": 1100.0,
                "source": "strategy",
            },
            {
                "_slot_event_seq": 3,
                "trade_date": dates[2],
                "stock_code": "BBB.SZ",
                "side": "buy",
                "qty": 50,
                "price": 20.0,
                "cash_delta": -1000.0,
                "source": "strategy",
            },
        ]
    )

    result = build_slot_broker_risk_fill_result(
        raw_processed_dfs={"slot_1": raw},
        risk_processed_dfs={"slot_1": risk},
        strategy_fills_dfs={"slot_1": strategy_fills},
        initial_slot_capital=1000.0,
        lot_size=1,
        allow_partial_fill=True,
        cost_cfg=_cost_config(),
    )

    accounting = result.daily_accounting_by_slot["slot_1"]
    assert result.fills_df.empty
    assert accounting["shares"].tolist() == [100, 0, 50]
    assert accounting["cash"].tolist() == pytest.approx([0.0, 1100.0, 100.0])
    assert accounting["position_value_abs"].tolist() == pytest.approx([1000.0, 0.0, 1000.0])
    assert accounting["equity"].tolist() == pytest.approx([1000.0, 1100.0, 1100.0])


def test_slot_shadow_target_uses_equity_and_rotation_cannot_create_leverage() -> None:
    dates = ["2024-01-02", "2024-01-03", "2024-01-04"]
    strategy_fills = pd.DataFrame(
        [
            {
                "_slot_event_seq": 1,
                "trade_date": dates[0],
                "stock_code": "AAA.SZ",
                "side": "buy",
                "qty": 100,
                "price": 10.0,
                "cash_delta": -1000.0,
                "source": "strategy",
            },
            {
                "_slot_event_seq": 2,
                "trade_date": dates[2],
                "stock_code": "AAA.SZ",
                "side": "sell",
                "qty": 100,
                "price": 20.0,
                "cash_delta": 2000.0,
                "source": "strategy",
            },
            {
                "_slot_event_seq": 3,
                "trade_date": dates[2],
                "stock_code": "BBB.SZ",
                "side": "buy",
                "qty": 100,
                "price": 20.0,
                "cash_delta": -2000.0,
                "source": "strategy",
            },
        ]
    )
    raw_frame = _raw_frame(dates, shares=[100, 100, 100], closes=[10.0, 20.0, 20.0])
    raw_frame.loc[2, "stock_code"] = "BBB.SZ"
    result = build_slot_broker_risk_fill_result(
        raw_processed_dfs={"slot_1": raw_frame},
        risk_processed_dfs={
            "slot_1": _risk_frame(
                dates,
                raw_ratios=[1.0, 1.0, 1.0],
                effective_ratios=[0.5, 0.5, 1.0],
                risk_states=["REDUCE_50", "REDUCE_50", "NORMAL"],
            )
        },
        strategy_fills_dfs={"slot_1": strategy_fills},
        initial_slot_capital=1000.0,
        lot_size=1,
        allow_partial_fill=True,
        cost_cfg=_cost_config(),
    )

    accounting = result.daily_accounting_by_slot["slot_1"]
    assert accounting["utilization_rate"].iloc[1] <= 0.5 + 1e-12
    assert (accounting["cash"] >= -1e-12).all()
    assert accounting["cash"].iloc[-1] == pytest.approx(0.0)
    assert accounting["shares"].iloc[-1] == 75
    assert accounting["position_value_abs"].iloc[-1] == pytest.approx(1500.0)
    assert result.fills_df["stock_code"].tolist() == ["AAA.SZ", "AAA.SZ"]
    rotation_buy = result.strategy_fills_df.iloc[-1]
    assert rotation_buy["stock_code"] == "BBB.SZ"
    assert int(rotation_buy["qty"]) == 75
    assert rotation_buy["reason"] == "partial_fill"


def test_slot_rotation_accounts_for_minimum_commission_before_targeting() -> None:
    dates = ["2024-01-02", "2024-01-03"]
    cost_cfg = _cost_config(enable=True, min_commission=5.0, include_buy_commission=False, include_sell_commission=True)
    strategy_fills = pd.DataFrame(
        [
            {
                "_slot_event_seq": 1,
                "trade_date": dates[0],
                "stock_code": "AAA.SZ",
                "side": "buy",
                "qty": 100,
                "price": 10.0,
                "cash_delta": -1000.0,
            },
            {
                "_slot_event_seq": 2,
                "trade_date": dates[1],
                "stock_code": "AAA.SZ",
                "side": "sell",
                "qty": 100,
                "price": 10.0,
                "cash_delta": 995.0,
            },
            {
                "_slot_event_seq": 3,
                "trade_date": dates[1],
                "stock_code": "BBB.SZ",
                "side": "buy",
                "qty": 100,
                "price": 9.95,
                "cash_delta": -995.0,
            },
        ]
    )
    raw_frame = _raw_frame(dates, shares=[100, 100], closes=[10.0, 9.95])
    raw_frame.loc[1, "stock_code"] = "BBB.SZ"
    result = build_slot_broker_risk_fill_result(
        raw_processed_dfs={"slot_1": raw_frame},
        risk_processed_dfs={
            "slot_1": _risk_frame(
                dates, raw_ratios=[1.0, 1.0], effective_ratios=[0.5, 1.0], risk_states=["REDUCE_50", "NORMAL"]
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
    assert (accounting["cash"] >= -1e-9).all()
    rotation_buy = result.strategy_fills_df.iloc[-1]
    assert rotation_buy["stock_code"] == "BBB.SZ"
    assert int(rotation_buy["qty"]) == 99
    assert rotation_buy["reason"] == "partial_fill"
    assert float(accounting["cash"].iloc[-1]) == pytest.approx(4.95)


def test_slot_position_ratio_tolerance_uses_smallest_lot_value() -> None:
    day = _primitive_day()
    state = _primitive_state(qty={"AAA.SZ": 10})
    assert position_ratio_tolerance(
        state, day, {"AAA.SZ": 10}, lot_size=1, equity=1000.0, valuation_price=valuation_price
    ) == pytest.approx(0.01)


def test_slot_project_post_sell_account_includes_sell_proceeds() -> None:
    day = _primitive_day()
    state = _primitive_state(cash=0.0, qty={"AAA.SZ": 100})
    cash, position_value, equity = project_post_sell_account(
        state,
        day,
        {},
        valuation_price=valuation_price,
        trade_price=trade_price,
        project_sell=lambda code, qty, price: build_risk_fill_row(
            day, state, stock_code=code, side="sell", qty=qty, raw_price=price, cost_cfg=None
        ),
    )
    assert cash == pytest.approx(1000.0)
    assert position_value == pytest.approx(0.0)
    assert equity == pytest.approx(1000.0)


def test_slot_adjust_targets_keeps_existing_target_when_constraints_are_met() -> None:
    day = _primitive_day(ratio=1.0)
    state = _primitive_state(cash=0.0, qty={"AAA.SZ": 100})
    adjusted = adjust_targets_for_sell_costs(
        state,
        day,
        {"AAA.SZ": 100},
        lot_size=1,
        valuation_price=valuation_price,
        trade_price=trade_price,
        project_sell=lambda code, qty, price: build_risk_fill_row(
            day, state, stock_code=code, side="sell", qty=qty, raw_price=price, cost_cfg=None
        ),
        failure_message=lambda: f"{day.slot_id} {day.trade_date.strftime('%Y-%m-%d')}: 风控目标无法同时满足非负现金与仓位上限。",
    )
    assert adjusted == {"AAA.SZ": 100}


def test_slot_desired_quantities_returns_empty_for_zero_target_ratio() -> None:
    day = _primitive_day(ratio=0.0)
    state = _primitive_state(cash=1000.0, qty={"AAA.SZ": 100})
    assert _desired_quantities(state, day, lot_size=1, cost_cfg=None) == {}
