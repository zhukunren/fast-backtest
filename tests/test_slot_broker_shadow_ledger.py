from __future__ import annotations

import pandas as pd
import pytest

from backtest.slot_broker_risk_fills import build_slot_broker_risk_fill_result
from core.exceptions import DataValidationError
from trading.market_rules import limit_price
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
        risk_processed_dfs={
            "slot_1": _risk_frame(
                dates,
                raw_ratios=[0.0, 1.0],
                effective_ratios=[0.0, 1.0],
            )
        },
        strategy_fills_dfs={"slot_1": strategy_fills},
        initial_slot_capital=100.0,
        lot_size=1,
        allow_partial_fill=True,
        cost_cfg=_cost_config(),
    )

    accounting = result.daily_accounting_by_slot["slot_1"]
    assert result.fills_df.empty
    assert accounting["position_value_abs"].tolist() == pytest.approx([0.0, 50.0])
    assert accounting["equity"].tolist() == pytest.approx([100.0, 50.0])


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
    assert result.fills_df["stock_code"].tolist() == ["AAA.SZ", "AAA.SZ"]
    rotation_buy = result.strategy_fills_df.iloc[-1]
    assert rotation_buy["stock_code"] == "BBB.SZ"
    assert int(rotation_buy["qty"]) == 75
    assert rotation_buy["reason"] == "partial_fill"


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
    assert (accounting["cash"] >= -1e-9).all()
    rotation_buy = result.strategy_fills_df.iloc[-1]
    assert rotation_buy["stock_code"] == "BBB.SZ"
    assert int(rotation_buy["qty"]) == 99
    assert rotation_buy["reason"] == "partial_fill"
    assert float(accounting["cash"].iloc[-1]) == pytest.approx(4.95)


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

from types import SimpleNamespace

from backtest.slot_broker_risk_execution import (
    affordable_risk_buy_qty,
    build_risk_fill_row,
    buy_preserves_account_constraints,
)
from backtest.slot_broker_risk_planning import (
    adjust_targets_for_sell_costs,
    append_risk_fill,
    desired_quantities,
    position_ratio_tolerance,
    project_post_sell_account,
    strategy_buy_guard,
)
from backtest.slot_broker_risk_primitives import (
    RiskDayContext,
    SlotShadowState,
    build_risk_day_context,
    build_slot_snapshot_by_date,
    constrained_risk_qty,
    normalize_strategy_slot_fills,
    overlay_snapshot_execution_quote,
    risk_trade_rejection,
    trade_price,
    valuation_price,
)


def _primitive_day(*, ratio: float = 0.5, positions: dict[str, dict[str, object]] | None = None) -> RiskDayContext:
    return RiskDayContext(
        slot_id="slot_1",
        trade_date=pd.Timestamp("2024-01-03"),
        raw_positions=positions or {"AAA.SZ": {"qty": 100, "close": 10.0, "trade_price": 10.0}},
        raw_ratio=1.0,
        effective_ratio=ratio,
        risk_state="REDUCE_50",
        dd_state="",
        risk_reason="净值风控",
        note="净值风控；风控调仓",
    )


def _primitive_state(*, cash: float = 1000.0, qty: dict[str, int] | None = None) -> SlotShadowState:
    return SlotShadowState(
        cash=cash,
        initial_capital=1000.0,
        next_order_idx=1,
        quantities=dict(qty or {}),
    )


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
    ("volume", "expected_trade_price"),
    [
        (None, 10.0),
        (1000.0, 10.0),
        (0.0, 0.0),
        (-1.0, 0.0),
        (float("nan"), 10.0),
    ],
)
def test_slot_snapshot_marks_only_current_valid_quotes(
    volume: float | None,
    expected_trade_price: float,
) -> None:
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
    day = build_risk_day_context(
        slot_id="slot_2",
        row=row,
        raw_positions={},
        raw_util_col="utilization_rate",
    )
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


def test_slot_execution_row_without_costs_is_cash_conserving() -> None:
    day = _primitive_day()
    state = _primitive_state()
    row = build_risk_fill_row(
        day,
        state,
        stock_code="AAA.SZ",
        side="buy",
        qty=10,
        raw_price=10.0,
        cost_cfg=_cost_config(enable=False),
    )
    assert row is not None
    assert row["cash_delta"] == pytest.approx(-100.0)
    assert row["total_cost"] == pytest.approx(0.0)
    assert row["shares_before"] == 0
    assert row["shares_after"] == 10


def test_slot_execution_row_applies_slippage_and_fee_components() -> None:
    day = _primitive_day()
    state = _primitive_state()
    row = build_risk_fill_row(
        day,
        state,
        stock_code="AAA.SZ",
        side="buy",
        qty=10,
        raw_price=10.0,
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
    assert build_risk_fill_row(day, state, stock_code="AAA.SZ", side="buy", qty=0, raw_price=10.0, cost_cfg=None) is None
    assert build_risk_fill_row(day, state, stock_code="AAA.SZ", side="buy", qty=1, raw_price=0.0, cost_cfg=None) is None
    assert build_risk_fill_row(day, state, stock_code="AAA.SZ", side="sell", qty=1, raw_price=float("nan"), cost_cfg=None) is None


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


def test_slot_position_ratio_tolerance_uses_smallest_lot_value() -> None:
    day = _primitive_day()
    state = _primitive_state(qty={"AAA.SZ": 10})
    assert position_ratio_tolerance(
        state,
        day,
        {"AAA.SZ": 10},
        lot_size=1,
        equity=1000.0,
    ) == pytest.approx(0.01)


def test_slot_project_post_sell_account_includes_sell_proceeds() -> None:
    day = _primitive_day()
    state = _primitive_state(cash=0.0, qty={"AAA.SZ": 100})
    cash, position_value, equity = project_post_sell_account(
        state,
        day,
        {},
        cost_cfg=None,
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
        cost_cfg=None,
    )
    assert adjusted == {"AAA.SZ": 100}


def test_slot_desired_quantities_returns_empty_for_zero_target_ratio() -> None:
    day = _primitive_day(ratio=0.0)
    state = _primitive_state(cash=1000.0, qty={"AAA.SZ": 100})
    assert desired_quantities(state, day, lot_size=1, cost_cfg=None) == {}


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


def test_slot_append_risk_fill_updates_cash_position_and_order_sequence() -> None:
    state = _primitive_state()
    fill = {
        "stock_code": "AAA.SZ",
        "side": "buy",
        "qty": 10,
        "cash_after": 900.0,
    }
    append_risk_fill(state, fill)
    assert state.quantities == {"AAA.SZ": 10}
    assert state.cash == pytest.approx(900.0)
    assert state.rows == [fill]
    assert state.next_order_idx == 2


def test_slot_append_risk_fill_rejects_oversell() -> None:
    state = _primitive_state(qty={"AAA.SZ": 5})
    with pytest.raises(DataValidationError, match="超过"):
        append_risk_fill(
            state,
            {
                "stock_code": "AAA.SZ",
                "side": "sell",
                "qty": 6,
                "cash_after": 1000.0,
            },
        )


def test_slot_append_risk_fill_ignores_unknown_side() -> None:
    state = _primitive_state()
    fill = {"stock_code": "AAA.SZ", "side": "hold", "qty": 10, "cash_after": 900.0}
    append_risk_fill(state, fill)
    assert state.rows == []
    assert state.cash == pytest.approx(1000.0)
