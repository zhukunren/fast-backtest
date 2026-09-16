from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from backtest.broker.engine import BrokerConfig, SimpleBroker


pytestmark = pytest.mark.unit


def _broker(*, enforce_t1=True):
    return SimpleBroker(BrokerConfig(initial_cash=100_000, enforce_t1=enforce_t1), SimpleNamespace(enable=False))


def test_only_previous_session_inventory_is_sellable_after_an_add():
    broker = _broker()
    broker.buy(trade_date="2025-01-03", stock_code="000001.SZ", price=10, qty=300)
    assert broker.sellable_qty("000001.SZ", trade_date="2025-01-03") == 0
    assert broker.sell(trade_date="2025-01-03", stock_code="000001.SZ", price=10) is None
    assert broker.orders[-1].reason == "t_plus_one"
    broker.buy(trade_date="2025-01-06", stock_code="000001.SZ", price=12, qty=200)
    assert broker.sellable_qty("000001.SZ", trade_date="2025-01-06") == 300
    fill = broker.sell(trade_date="2025-01-06", stock_code="000001.SZ", price=11, qty=500)
    assert fill.qty == 300
    assert broker.position_qty("000001.SZ") == 200
    assert broker.orders[-1].requested_qty == 500
    assert broker.orders[-1].remaining_qty == 200
    assert broker.sellable_qty("000001.SZ", trade_date="2025-01-06") == 0
    assert broker.sellable_qty("000001.SZ", trade_date="2025-01-07") == 200
    assert broker.cash == 97_900


def test_settlement_reset_and_out_of_order_dates_cannot_corrupt_account():
    broker = _broker()
    broker.buy(trade_date="2025-01-06", stock_code="000001.SZ", price=10, qty=100)
    cash = broker.cash
    with pytest.raises(ValueError, match="non-decreasing"):
        broker.buy(trade_date="2025-01-03", stock_code="000001.SZ", price=10, qty=100)
    assert broker.cash == cash
    broker.reset()
    assert broker.sellable_qty("000001.SZ", trade_date="2025-01-03") == 0
    assert broker.cash == 100_000


@pytest.mark.parametrize("budget", [2_000, np.int64(2_000), np.float32(2_000)])
def test_budgeted_buy_limits_actual_cash_debit_without_changing_cash_balance(budget):
    broker = _broker()
    fill = broker.buy(trade_date="2025-01-03", stock_code="000001.SZ", price=10, qty=500, cash_budget=budget)
    assert fill.qty == 200
    assert broker.cash == 98_000
    assert broker.position_qty("000001.SZ") == 200
    assert broker.sellable_qty("000001.SZ", trade_date="2025-01-03") == 0


@pytest.mark.parametrize("budget", [True, False, np.bool_(True), np.bool_(False), "2000", 2000j])
def test_invalid_budget_does_not_mutate_account_or_settlement(budget):
    broker = _broker()
    broker.buy(trade_date="2025-01-03", stock_code="000001.SZ", price=10, qty=100)
    with pytest.raises(ValueError, match="real number"):
        broker.buy(trade_date="2025-01-06", stock_code="000001.SZ", price=10,
                   qty=100, cash_budget=budget)
    assert broker.cash == 99_000
    assert broker.position_qty("000001.SZ") == 100
    assert len(broker.orders) == len(broker.fills) == 1
    assert broker.sellable_qty("000001.SZ", trade_date="2025-01-03") == 0


def test_legacy_broker_keeps_existing_settlement_semantics():
    broker = _broker(enforce_t1=False)
    broker.buy(trade_date="2025-01-03", stock_code="000001.SZ", price=10, qty=100)
    assert broker.sell(trade_date="2025-01-03", stock_code="000001.SZ", price=10).qty == 100
    assert broker.cash == 100_000


@pytest.mark.parametrize("enforce_t1", [False, True])
def test_settled_odd_lot_can_be_sold_after_same_day_add(enforce_t1):
    broker = _broker(enforce_t1=enforce_t1)
    broker.buy(trade_date="2025-01-02", stock_code="688001.SH", price=10, qty=250)
    broker.sell(trade_date="2025-01-03", stock_code="688001.SH", price=10, qty=200)
    broker.buy(trade_date="2025-01-06", stock_code="688001.SH", price=10, qty=200)
    assert broker.position_qty("688001.SH") == 250
    order_count = len(broker.orders)

    fill = broker.sell(trade_date="2025-01-06", stock_code="688001.SH", price=10, qty=50)

    if enforce_t1:
        assert fill is not None and fill.qty == 50
        assert broker.position_qty("688001.SH") == 200
        assert broker.sellable_qty("688001.SH", trade_date="2025-01-06") == 0
        assert broker.orders[-1].remaining_qty == 0
        assert broker.cash == 98_000
    else:
        assert fill is None
        assert broker.position_qty("688001.SH") == 250
        assert len(broker.orders) == order_count
        assert broker.cash == 97_500
