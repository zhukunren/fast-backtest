from __future__ import annotations

from dataclasses import dataclass
import math
from types import SimpleNamespace
from typing import Any

import pytest

from backtest.broker import BrokerConfig, SimpleBroker


pytestmark = pytest.mark.unit


ACCOUNTING_ABS_TOL = 1e-9


@dataclass(frozen=True)
class _BrokerSnapshot:
    cash: float
    positions: dict[str, int]
    order_count: int
    fill_count: int


def _cost_config() -> SimpleNamespace:
    return SimpleNamespace(
        enable=True,
        commission_rate=0.001,
        min_commission=0.0,
        stamp_duty_rate=0.001,
        slippage_bps=5.0,
        include_buy_commission=True,
        include_sell_commission=True,
    )


def _broker() -> SimpleBroker:
    return SimpleBroker(
        cfg=BrokerConfig(
            initial_cash=10_000.0,
            lot_size=10,
            allow_partial_fill=True,
            cash_buffer_pct=0.0,
            max_positions=2,
        ),
        cost_cfg=_cost_config(),
    )


def _snapshot(broker: SimpleBroker) -> _BrokerSnapshot:
    return _BrokerSnapshot(
        cash=float(broker.cash),
        positions={code: int(position.qty) for code, position in broker.positions.items()},
        order_count=len(broker.orders),
        fill_count=len(broker.fills),
    )


def _assert_equity_identity(broker: SimpleBroker, *, step: int) -> None:
    quotes = {
        code: float(position.last_price) + step * 0.01
        for code, position in broker.positions.items()
    }
    position_market_value = math.fsum(
        int(position.qty) * quotes[code]
        for code, position in broker.positions.items()
    )
    expected_equity = math.fsum([float(broker.cash), position_market_value])

    assert broker.equity(quotes) == pytest.approx(
        expected_equity,
        rel=0.0,
        abs=ACCOUNTING_ABS_TOL,
    )


def _assert_transition_invariants(
    broker: SimpleBroker,
    *,
    before: _BrokerSnapshot,
    step: int,
) -> None:
    after = _snapshot(broker)
    new_orders = broker.orders[before.order_count :]
    new_fills = broker.fills[before.fill_count :]

    if not new_orders:
        assert not new_fills
    if not new_fills:
        assert after.cash == pytest.approx(before.cash, rel=0.0, abs=ACCOUNTING_ABS_TOL)
        assert after.positions == before.positions

    filled_orders = {order.order_id: order for order in broker.orders if order.status == "filled"}
    assert {fill.order_id for fill in broker.fills} <= set(filled_orders)

    expected_positions = dict(before.positions)
    for fill in new_fills:
        order = filled_orders[fill.order_id]
        assert (fill.side, fill.stock_code, fill.qty, fill.price) == (
            order.side,
            order.stock_code,
            order.qty,
            order.price,
        )
        assert fill.qty > 0
        held_before = expected_positions.get(fill.stock_code, 0)
        if fill.side == "buy":
            expected_positions[fill.stock_code] = held_before + fill.qty
        else:
            assert fill.qty <= held_before
            remaining = held_before - fill.qty
            if remaining:
                expected_positions[fill.stock_code] = remaining
            else:
                expected_positions.pop(fill.stock_code, None)

    assert after.positions == expected_positions
    assert all(qty >= 0 for qty in after.positions.values())
    assert after.cash == pytest.approx(
        math.fsum([before.cash, *(fill.cash_delta for fill in new_fills)]),
        rel=0.0,
        abs=ACCOUNTING_ABS_TOL,
    )
    _assert_equity_identity(broker, step=step)


def test_broker_state_transitions_preserve_accounting_invariants() -> None:
    broker = _broker()
    operations: list[tuple[str, dict[str, Any]]] = [
        (
            "buy",
            {"trade_date": "2024-01-02", "stock_code": "AAA.SZ", "price": 10.03, "qty": 0},
        ),
        (
            "sell",
            {"trade_date": "2024-01-02", "stock_code": "MISSING.SZ", "price": 8.0},
        ),
        (
            "buy",
            {"trade_date": "2024-01-03", "stock_code": "AAA.SZ", "price": 10.03, "qty": 230},
        ),
        (
            "buy",
            {"trade_date": "2024-01-03", "stock_code": "BBB.SZ", "price": 20.07, "qty": 170},
        ),
        (
            "buy",
            {"trade_date": "2024-01-04", "stock_code": "CCC.SZ", "price": 15.01, "qty": 110},
        ),
        (
            "sell",
            {"trade_date": "2024-01-05", "stock_code": "AAA.SZ", "price": 11.11, "qty": 99_999},
        ),
        (
            "buy",
            {"trade_date": "2024-01-05", "stock_code": "CCC.SZ", "price": 15.01, "qty": 110},
        ),
        (
            "sell",
            {"trade_date": "2024-01-08", "stock_code": "CCC.SZ", "price": 15.5, "qty": -1},
        ),
        (
            "close_all",
            {"trade_date": "2024-01-09", "price_map": {"BBB.SZ": 19.75}},
        ),
    ]

    for step, (method_name, kwargs) in enumerate(operations, start=1):
        before = _snapshot(broker)
        getattr(broker, method_name)(**kwargs)
        _assert_transition_invariants(broker, before=before, step=step)

    assert set(broker.positions) == {"CCC.SZ"}


def test_close_all_without_a_held_quote_creates_no_order_or_fill() -> None:
    broker = _broker()
    assert broker.buy(
        trade_date="2024-01-02",
        stock_code="AAA.SZ",
        price=10.0,
        qty=100,
    ) is not None
    before = _snapshot(broker)

    broker.close_all(
        trade_date="2024-01-03",
        price_map={"UNHELD.SZ": 20.0},
    )

    _assert_transition_invariants(broker, before=before, step=1)
