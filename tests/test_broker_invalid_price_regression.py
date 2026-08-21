from __future__ import annotations

import math
import sys
from types import SimpleNamespace

import pytest

from backtest.broker import BrokerConfig, SimpleBroker


pytestmark = pytest.mark.unit


INVALID_RAW_PRICES = [
    pytest.param(math.nan, id="nan"),
    pytest.param(math.inf, id="positive-infinity"),
    pytest.param(-math.inf, id="negative-infinity"),
    pytest.param(0.0, id="zero"),
    pytest.param(-1.0, id="negative"),
]
INVALID_BUY_PRICES = [
    *INVALID_RAW_PRICES,
    pytest.param(sys.float_info.max, id="overflow-after-buy-slippage"),
]
INVALID_SELL_PRICES = [
    *INVALID_BUY_PRICES,
    pytest.param(0.001, id="zero-after-sell-tick-rounding"),
]
_MISSING_SLIPPAGE = object()
INVALID_SLIPPAGE_CONFIGS = [
    pytest.param(_MISSING_SLIPPAGE, id="missing"),
    pytest.param(None, id="none"),
    pytest.param("bad", id="non-numeric"),
    pytest.param(math.nan, id="nan"),
    pytest.param(math.inf, id="positive-infinity"),
    pytest.param(-math.inf, id="negative-infinity"),
    pytest.param(-1.0, id="negative"),
    pytest.param(10**400, id="float-overflow"),
]


def _broker() -> SimpleBroker:
    return SimpleBroker(
        cfg=BrokerConfig(
            initial_cash=10_000.0,
            lot_size=10,
            allow_partial_fill=True,
            cash_buffer_pct=0.0,
        ),
        cost_cfg=SimpleNamespace(
            enable=True,
            commission_rate=0.001,
            min_commission=0.0,
            stamp_duty_rate=0.001,
            slippage_bps=5.0,
            include_buy_commission=True,
            include_sell_commission=True,
        ),
    )


def _account_state(
    broker: SimpleBroker,
) -> tuple[float, dict[str, tuple[int, float, float, str | None]], int]:
    return (
        float(broker.cash),
        {
            code: (
                int(position.qty),
                float(position.avg_cost),
                float(position.last_price),
                position.last_date,
            )
            for code, position in broker.positions.items()
        },
        len(broker.fills),
    )


@pytest.mark.parametrize("invalid_price", INVALID_BUY_PRICES)
def test_buy_rejects_invalid_price_without_fill_or_account_change(invalid_price: float) -> None:
    broker = _broker()
    before = _account_state(broker)

    fill = broker.buy(
        trade_date="2024-01-02",
        stock_code="AAA.SZ",
        price=invalid_price,
        qty=100,
    )

    assert fill is None
    assert _account_state(broker) == before


@pytest.mark.parametrize("invalid_price", INVALID_SELL_PRICES)
def test_sell_rejects_invalid_price_without_fill_or_account_change(invalid_price: float) -> None:
    broker = _broker()
    assert broker.buy(
        trade_date="2024-01-02",
        stock_code="AAA.SZ",
        price=10.0,
        qty=100,
    ) is not None
    before = _account_state(broker)

    fill = broker.sell(
        trade_date="2024-01-03",
        stock_code="AAA.SZ",
        price=invalid_price,
    )

    assert fill is None
    assert _account_state(broker) == before


@pytest.mark.parametrize("invalid_price", INVALID_SELL_PRICES)
def test_close_all_rejects_invalid_held_quote_without_fill(invalid_price: float) -> None:
    broker = _broker()
    assert broker.buy(
        trade_date="2024-01-02",
        stock_code="AAA.SZ",
        price=10.0,
        qty=100,
    ) is not None
    before = _account_state(broker)

    broker.close_all(
        trade_date="2024-01-03",
        price_map={"AAA.SZ": invalid_price},
    )

    assert _account_state(broker) == before


@pytest.mark.parametrize("invalid_price", INVALID_RAW_PRICES)
def test_mark_to_market_keeps_last_valid_quote_for_invalid_quote(invalid_price: float) -> None:
    broker = _broker()
    assert broker.buy(
        trade_date="2024-01-02",
        stock_code="AAA.SZ",
        price=10.0,
        qty=100,
    ) is not None
    last_valid_price = broker.positions["AAA.SZ"].last_price
    expected_equity = broker.mark_to_market({}, trade_date="2024-01-02")

    equity = broker.mark_to_market(
        {"AAA.SZ": invalid_price},
        trade_date="2024-01-03",
    )

    assert equity == expected_equity
    assert broker.positions["AAA.SZ"].last_price == last_valid_price


def test_sell_cash_overflow_does_not_leave_a_filled_order_or_change_account() -> None:
    broker = SimpleBroker(
        cfg=BrokerConfig(
            initial_cash=sys.float_info.max,
            lot_size=1,
            allow_partial_fill=True,
            cash_buffer_pct=0.0,
        ),
        cost_cfg=SimpleNamespace(enable=False),
    )
    assert broker.buy(
        trade_date="2024-01-02",
        stock_code="AAA.SZ",
        price=10.0,
        qty=1,
    ) is not None
    before = _account_state(broker)
    order_count = len(broker.orders)

    fill = broker.sell(
        trade_date="2024-01-03",
        stock_code="AAA.SZ",
        price=sys.float_info.max,
    )

    assert fill is None
    assert len(broker.orders) == order_count
    assert _account_state(broker) == before


@pytest.mark.parametrize("side", ["buy", "sell"])
@pytest.mark.parametrize("invalid_slippage", INVALID_SLIPPAGE_CONFIGS)
def test_invalid_enabled_slippage_config_cannot_create_fill(
    side: str,
    invalid_slippage: object,
) -> None:
    broker = _broker()
    if side == "sell":
        assert broker.buy(
            trade_date="2024-01-02",
            stock_code="AAA.SZ",
            price=10.0,
            qty=100,
        ) is not None
    broker.cost_cfg = (
        SimpleNamespace(enable=True)
        if invalid_slippage is _MISSING_SLIPPAGE
        else SimpleNamespace(enable=True, slippage_bps=invalid_slippage)
    )
    before = _account_state(broker)

    fill = getattr(broker, side)(
        trade_date="2024-01-03",
        stock_code="AAA.SZ",
        price=10.0,
        qty=100,
    )

    assert fill is None
    assert _account_state(broker) == before
