"""Shared risk math keeps both ledgers' activation and live-state semantics."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from backtest.broker.risk_fill_primitives import RiskLedger
from backtest.risk.execution import RiskOrderRules, reconcile_risk_positions, strategy_buy_guard, strategy_buy_rejection
from tests_support.slot_broker import cost_config, primitive_day


@pytest.mark.parametrize(
    ("prices", "cash", "delta", "qty", "fill_price", "expected"),
    [
        ({"A": 10.0}, 1000.0, -1000.0, 100, 10.0, "risk_position_cap"),
        ({"A": 10.0}, 2000.0, -1000.0, 100, 10.0, None),
        ({"A": float("nan")}, 2000.0, -1000.0, 100, "10", None),
        ({"A": 0.0}, 2000.0, -1000.0, 100, None, "missing_valuation_price"),
        ({"A": 10.0, "B": 0.0}, 2000.0, -1000.0, 100, 10.0, "missing_valuation_price"),
        ({"A": 10.0}, float("nan"), -1000.0, 100, 10.0, "risk_position_cap"),
        ({"A": 10.0}, 0.0, -1000.0, 100, 10.0, "risk_position_cap"),
    ],
)
def test_strategy_buy_projection(prices, cash, delta, qty, fill_price, expected):
    quantities = {"B": 1} if "B" in prices else {}
    original = dict(quantities)
    assert (
        strategy_buy_rejection(
            quantities=quantities,
            cash=cash,
            cap=0.5,
            fill={"stock_code": " A ", "price": fill_price},
            qty=qty,
            cash_delta=delta,
            valuation_price=prices.get,
        )
        == expected
    )
    assert quantities == original


def test_risk_guard_reads_live_ledger_after_risk_reduction():
    ledger = RiskLedger(cash=2000.0)
    day = SimpleNamespace(effective_ratio=0.5)

    def valuation_price(_ledger, _day, _code):
        return 10.0

    assert strategy_buy_guard(ledger, day, has_prior_risk_reduction=False, valuation_price=valuation_price) is None
    guard = strategy_buy_guard(ledger, day, has_prior_risk_reduction=True, valuation_price=valuation_price)
    assert guard is not None
    assert guard({"stock_code": "A", "price": 10}, 100, -1000) is None
    ledger.cash = 1000.0
    assert guard({"stock_code": "A", "price": 10}, 100, -1000) == "risk_position_cap"
    day.effective_ratio = 1.0
    assert strategy_buy_guard(ledger, day, has_prior_risk_reduction=True, valuation_price=valuation_price) is None


def test_risk_reconciliation_funds_buy_with_later_sorting_sell():
    ledger = RiskLedger(cash=0.0, qty={"600002.SH": 100})
    day = primitive_day(ratio=1.0)
    reduced = reconcile_risk_positions(
        ledger,
        day,
        {"600001.SH": 100},
        rules=RiskOrderRules(lot_size=100, allow_partial_fill=False, cost_cfg=None, trade_constraints=None),
        execution_quote=lambda _code, _side: (10.0, None),
        valuation_price=lambda _ledger, _day, _code: 10.0,
    )
    assert reduced == {"600002.SH"}
    assert [(fill["stock_code"], fill["side"], fill["qty"]) for fill in ledger.rows] == [
        ("600002.SH", "sell", 100),
        ("600001.SH", "buy", 100),
    ]
    assert [event["order_id"] for event in ledger.risk_events] == ["risk_1", "risk_2"]
    assert ledger.qty == {"600001.SH": 100}
    assert ledger.cash == 0.0


@pytest.mark.parametrize(
    ("cash", "minimum_fee", "qty", "lot_size", "cap", "expected"),
    [
        (2000.0, 0.0, 100, 1, 0.5, True),
        (2000.0, 0.0, 101, 1, 0.5, True),
        (2000.0, 0.0, 102, 1, 0.5, False),
        (2000.0, 0.0, 150, 100, 0.5, True),
        (1000.0, 1.0, 100, 1, 1.0, False),
        (0.0, 0.0, 0, 1, 0.5, False),
    ],
)
def test_risk_restoration_projects_fees_and_lot_tolerance_without_fill_history(
    cash, minimum_fee, qty, lot_size, cap, expected
):
    from backtest.risk import execution as risk_execution

    ledger = SimpleNamespace(cash=cash, qty={})
    assert (
        risk_execution.risk_buy_preserves_constraints(
            ledger,
            SimpleNamespace(effective_ratio=cap),
            code="AAA.SZ",
            qty=qty,
            price=10.0,
            lot_size=lot_size,
            cost_cfg=cost_config(enable=bool(minimum_fee), min_commission=minimum_fee),
            valuation_price=lambda *a: 10.0,
        )
        is expected
    )
    assert ledger.cash == cash
    assert ledger.qty == {}


def test_risk_restoration_rejects_unprojectable_execution():
    from backtest.risk import execution as risk_execution

    assert not risk_execution.risk_buy_preserves_constraints(
        SimpleNamespace(cash=1000, qty={}),
        SimpleNamespace(effective_ratio=0.5),
        code="AAA.SZ",
        qty=100,
        price=0,
        lot_size=1,
        cost_cfg=None,
        valuation_price=lambda *a: 10.0,
    )
