from __future__ import annotations

import pandas as pd
import pytest

from backtest.slot_broker_risk_fills import build_slot_broker_risk_fill_result
from core.exceptions import DataValidationError
from tests_support.slot_broker import (
    cost_config as _cost_config,
    raw_frame as _raw_frame,
    risk_frame as _risk_frame,
    strategy_buy_fill as _strategy_buy_fill,
)


pytestmark = pytest.mark.unit


def test_slot_shadow_ledger_honors_disabled_transaction_costs() -> None:
    dates = ["2024-01-02", "2024-01-03"]
    disabled_cost_cfg = _cost_config(
        enable=False,
        commission_rate=0.01,
        min_commission=5.0,
        stamp_duty_rate=0.01,
        slippage_bps=100.0,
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
        raw_processed_dfs={
            "slot_1": _raw_frame(dates, shares=[100, 0], closes=[10.0, 10.0]),
        },
        risk_processed_dfs={
            "slot_1": _risk_frame(
                dates,
                raw_ratios=[1.0, 0.0],
                effective_ratios=[0.5, 0.0],
                risk_states=["REDUCE_50", "REDUCE_50"],
            ),
        },
        strategy_fills_dfs={"slot_1": strategy_fills},
        initial_slot_capital=1000.0,
        lot_size=1,
        allow_partial_fill=True,
        cost_cfg=disabled_cost_cfg,
        strategy_cost_cfg=disabled_cost_cfg,
    )

    risk_fill = result.fills_df.iloc[0]
    accounting = result.daily_accounting_by_slot["slot_1"]
    assert float(risk_fill["price"]) == pytest.approx(10.0)
    assert float(risk_fill["commission"]) == 0.0
    assert float(risk_fill["stamp_tax"]) == 0.0
    assert float(risk_fill["slippage_cost"]) == 0.0
    assert accounting["cash"].tolist() == pytest.approx([500.0, 1000.0])
    assert accounting["strategy_total_cost"].tolist() == [0.0, 0.0]
    assert accounting["equity"].tolist() == pytest.approx([1000.0, 1000.0])


@pytest.mark.parametrize("cash_delta", [float("nan"), float("inf"), -float("inf")])
def test_slot_shadow_ledger_rejects_non_finite_strategy_cash_delta(
    cash_delta: float,
) -> None:
    dates = ["2024-01-02"]
    with pytest.raises(DataValidationError, match="cash_delta"):
        build_slot_broker_risk_fill_result(
            raw_processed_dfs={
                "slot_1": _raw_frame(dates, shares=[100], closes=[10.0]),
            },
            risk_processed_dfs={
                "slot_1": _risk_frame(
                    dates,
                    raw_ratios=[1.0],
                    effective_ratios=[1.0],
                ),
            },
            strategy_fills_dfs={
                "slot_1": _strategy_buy_fill(
                    trade_date=dates[0],
                    qty=100,
                    cash_delta=cash_delta,
                ),
            },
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
        [str(value.date()) for value in dates],
        raw_ratios=[1.0, 0.0, 1.0],
        effective_ratios=[1.0, 0.0, 1.0],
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


def test_missing_strategy_exit_fails_when_old_position_has_no_current_quote() -> None:
    dates = ["2024-01-02", "2024-01-03"]
    with pytest.raises(DataValidationError, match="缺少 AAA.SZ 的有效收盘价"):
        build_slot_broker_risk_fill_result(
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
            ),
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
    last_risk_fill = result.fills_df.iloc[-1]
    assert last_risk_fill["stock_code"] == "BBB.SZ"
    assert last_risk_fill["side"] == "sell"
    assert int(last_risk_fill["shares_after"]) == 75


def test_slot_risk_fills_reject_stale_held_quote_as_trade_price() -> None:
    dates = ["2024-01-02", "2024-01-03"]
    raw = _raw_frame(dates, shares=[100, 100], closes=[10.0, 10.0])
    raw["volume"] = [1000.0, 0.0]

    with pytest.raises(DataValidationError, match="缺少 AAA.SZ 的有效收盘价"):
        build_slot_broker_risk_fill_result(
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


def test_slot_rotation_accounts_for_minimum_commission_before_targeting() -> None:
    dates = ["2024-01-02", "2024-01-03"]
    cost_cfg = _cost_config(
        enable=True,
        min_commission=5.0,
        include_buy_commission=False,
        include_sell_commission=True,
    )
    strategy_fills = pd.DataFrame(
        [
            {"_slot_event_seq": 1, "trade_date": dates[0], "stock_code": "AAA.SZ", "side": "buy", "qty": 100, "price": 10.0, "cash_delta": -1000.0},
            {"_slot_event_seq": 2, "trade_date": dates[1], "stock_code": "AAA.SZ", "side": "sell", "qty": 100, "price": 10.0, "cash_delta": 995.0},
            {"_slot_event_seq": 3, "trade_date": dates[1], "stock_code": "BBB.SZ", "side": "buy", "qty": 100, "price": 9.95, "cash_delta": -995.0},
        ]
    )
    raw_frame = _raw_frame(dates, shares=[100, 100], closes=[10.0, 9.95])
    raw_frame.loc[1, "stock_code"] = "BBB.SZ"
    result = build_slot_broker_risk_fill_result(
        raw_processed_dfs={"slot_1": raw_frame},
        risk_processed_dfs={
            "slot_1": _risk_frame(
                dates,
                raw_ratios=[1.0, 1.0],
                effective_ratios=[0.5, 1.0],
                risk_states=["REDUCE_50", "NORMAL"],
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
    final_fill = result.fills_df.iloc[-1]
    assert (accounting["cash"] >= -1e-9).all()
    assert final_fill["stock_code"] == "BBB.SZ"
    assert int(final_fill["qty"]) == 2
    assert int(final_fill["shares_after"]) == 98
    assert float(accounting["cash"].iloc[-1]) == pytest.approx(9.9)
