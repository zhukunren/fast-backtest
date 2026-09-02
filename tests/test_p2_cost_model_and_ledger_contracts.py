from __future__ import annotations

from types import SimpleNamespace

import pytest

from backtest.costs import (
    calculate_execution_cost,
    max_affordable_execution,
)
from backtest.ledger_contracts import (
    DailySnapshot,
    FillEvent,
    OrderIntent,
    validate_ledger_invariants,
)


def _cost_config(**overrides: object) -> SimpleNamespace:
    values = {
        "enable": True,
        "commission_rate": 0.0001,
        "min_commission": 5.0,
        "stamp_duty_rate": 0.001,
        "slippage_bps": 5.0,
        "include_buy_commission": True,
        "include_sell_commission": True,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_canonical_cost_model_applies_adverse_tick_rounding_once() -> None:
    buy = calculate_execution_cost(
        10.001,
        side="buy",
        qty=100,
        cfg=_cost_config(),
    )
    assert buy is not None
    assert buy.execution_price == 10.01
    assert buy.notional == pytest.approx(1001.0)
    assert buy.commission == pytest.approx(5.0)
    assert buy.stamp_tax == pytest.approx(0.0)
    assert buy.slippage_cost == pytest.approx(0.9)
    assert buy.total_cost == pytest.approx(5.0)
    assert buy.economic_total == pytest.approx(5.9)
    assert buy.cash_delta == pytest.approx(-1006.0)

    sell = calculate_execution_cost(
        10.009,
        side="sell",
        qty=100,
        cfg=_cost_config(),
    )
    assert sell is not None
    assert sell.execution_price == 10.0
    assert sell.notional == pytest.approx(1000.0)
    assert sell.commission == pytest.approx(5.0)
    assert sell.stamp_tax == pytest.approx(1.0)
    assert sell.slippage_cost == pytest.approx(0.9)
    assert sell.cash_delta == pytest.approx(994.0)


def test_canonical_cost_model_handles_disabled_costs_and_invalid_prices() -> None:
    disabled = calculate_execution_cost(
        10.001,
        side="buy",
        qty=100,
        cfg=_cost_config(enable=False),
    )
    assert disabled is not None
    assert disabled.execution_price == pytest.approx(10.001)
    assert disabled.notional == pytest.approx(1000.1)
    assert disabled.cash_delta == pytest.approx(-1000.1)
    assert disabled.economic_total == pytest.approx(0.0)

    assert calculate_execution_cost(0, side="buy", qty=100, cfg=_cost_config()) is None
    assert calculate_execution_cost(10, side="buy", qty=0, cfg=_cost_config()) is None


def test_max_affordable_execution_respects_cash_and_market_lot_rules() -> None:
    regular = max_affordable_execution(
        cash=1_000.0,
        qty_limit=1_000,
        lot_size=100,
        raw_price=10.0,
        cfg=_cost_config(enable=False),
        stock_code="000001.SZ",
    )
    assert regular is not None
    assert regular.qty == 100
    assert regular.cash_required == pytest.approx(1_000.0)

    star = max_affordable_execution(
        cash=2_500.0,
        qty_limit=250,
        lot_size=100,
        raw_price=10.0,
        cfg=_cost_config(enable=False),
        stock_code="688001.SH",
    )
    assert star is not None
    assert star.qty == 250


def test_typed_ledger_contracts_preserve_order_fill_and_daily_accounting() -> None:
    order = OrderIntent(
        order_id="order_1",
        trade_date="2024-01-02",
        stock_code="AAA.SZ",
        side="buy",
        requested_qty=100,
        filled_qty=60,
        price=10.0,
        status="filled",
    )
    fill = FillEvent(
        order_id="order_1",
        trade_date="2024-01-02",
        stock_code="AAA.SZ",
        side="buy",
        qty=60,
        price=10.0,
        commission=0.0,
        stamp_tax=0.0,
        slippage_cost=0.0,
        total_cost=0.0,
        cash_delta=-600.0,
        cash_before=1_000.0,
        cash_after=400.0,
        requested_qty=100,
    )
    snapshot = DailySnapshot(
        trade_date="2024-01-02",
        cash=400.0,
        position_value=600.0,
        equity=1_000.0,
        utilization_rate=0.6,
    )

    assert order.to_record()["remaining_qty"] == 40
    assert fill.remaining_qty == 40
    validate_ledger_invariants([order], [fill], [snapshot])


def test_typed_ledger_contract_rejects_orphan_fill_and_bad_snapshot() -> None:
    orphan = FillEvent(
        order_id="missing",
        trade_date="2024-01-02",
        stock_code="AAA.SZ",
        side="buy",
        qty=1,
        price=1.0,
        commission=0.0,
        stamp_tax=0.0,
        slippage_cost=0.0,
        total_cost=0.0,
        cash_delta=-1.0,
    )
    with pytest.raises(ValueError):
        validate_ledger_invariants([], [orphan])

    with pytest.raises(ValueError):
        DailySnapshot(
            trade_date="2024-01-02",
            cash=100.0,
            position_value=20.0,
            equity=100.0,
        )
