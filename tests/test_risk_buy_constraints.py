"""Shared risk math keeps both ledgers' activation and live-state semantics."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from backtest import slot_broker_risk_fills as slot
from backtest.broker import risk_fills as broker
from backtest.risk_execution import strategy_buy_rejection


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


@pytest.mark.parametrize(
    "module,quantity_key,reduction_key",
    [(broker, "qty", "risk_reduced_codes"), (slot, "quantities", "has_prior_risk_reduction")],
)
def test_engine_guards_keep_activation_and_read_live_ledger(monkeypatch, module, quantity_key, reduction_key):
    ledger = SimpleNamespace(cash=2000.0, **{quantity_key: {}, reduction_key: False})
    day = SimpleNamespace(effective_ratio=0.5)
    monkeypatch.setattr(module, "valuation_price" if module is broker else "_valuation_price", lambda *_: 10.0)
    assert module._strategy_buy_guard(ledger, day) is None
    setattr(ledger, reduction_key, {"A"} if module is broker else True)
    guard = module._strategy_buy_guard(ledger, day)
    assert guard({"stock_code": "A", "price": 10}, 100, -1000) is None
    ledger.cash = 1000.0
    assert guard({"stock_code": "A", "price": 10}, 100, -1000) == "risk_position_cap"
    day.effective_ratio = 1.0
    assert module._strategy_buy_guard(ledger, day) is None


@pytest.mark.parametrize(
    ("cash", "cash_delta", "qty", "lot_size", "cap", "expected"),
    [
        (2000.0, -1000.0, 100, 1, 0.5, True),
        (2000.0, -1010.0, 101, 1, 0.5, True),
        (2000.0, -1020.0, 102, 1, 0.5, False),
        (2000.0, -1500.0, 150, 100, 0.5, True),
        (1000.0, -1001.0, 100, 1, 1.0, False),
        (0.0, 0.0, 0, 1, 0.5, False),
    ],
)
def test_risk_restoration_keeps_lot_tolerance(monkeypatch, cash, cash_delta, qty, lot_size, cap, expected):
    from backtest import risk_execution

    ledger = SimpleNamespace(cash=cash, qty={})
    monkeypatch.setattr(risk_execution, "new_risk_row", lambda *a, **kw: {"cash_delta": cash_delta})
    assert (
        risk_execution.risk_buy_preserves_constraints(
            ledger,
            SimpleNamespace(effective_ratio=cap),
            code="AAA.SZ",
            qty=qty,
            price=10.0,
            lot_size=lot_size,
            cost_cfg=None,
            valuation_price=lambda *a: 10.0,
        )
        is expected
    )
    assert ledger.cash == cash
    assert ledger.qty == {}


def test_risk_restoration_rejects_unprojectable_execution(monkeypatch):
    from backtest import risk_execution

    monkeypatch.setattr(risk_execution, "new_risk_row", lambda *a, **kw: None)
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
