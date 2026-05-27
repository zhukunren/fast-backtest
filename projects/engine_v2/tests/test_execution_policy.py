from __future__ import annotations

import pandas as pd
import pytest

from engine_v2.api.models import RunSpec, ShortBorrowRateTier
from engine_v2.data import MarketDataBundle, PricePanel, TradingCalendar
from engine_v2.domain import ExecutionSide, ExecutionTiming, Frequency, OrderType, TimeInForce
from engine_v2.domain.orders import Order
from engine_v2.execution import LongOnlyNextOpenExecutionPolicy, LongShortNextOpenExecutionPolicy


pytestmark = pytest.mark.unit


def _make_run_spec(
    *,
    initial_cash: float = 10_000.0,
    max_margin_loan: float = 0.0,
    margin_interest_daily_rate: float = 0.0,
    intraday_credit_limit: float = 0.0,
    margin_buffer_ratio: float = 0.0,
    long_maintenance_margin_ratio: float = 0.0,
    short_maintenance_margin_ratio: float = 0.0,
    house_maintenance_margin_buffer_ratio: float = 0.0,
    short_borrow_daily_rate: float = 0.0,
    short_borrow_rate_tiers: tuple[ShortBorrowRateTier, ...] = (),
) -> RunSpec:
    return RunSpec(
        start_date="2024-01-02",
        end_date="2024-01-31",
        universe=("AAA.SZ", "BBB.SZ", "CCC.SZ", "DDD.SZ"),
        benchmark=None,
        frequency=Frequency.DAILY,
        execution_timing=ExecutionTiming.NEXT_OPEN,
        initial_cash=initial_cash,
        max_margin_loan=max_margin_loan,
        margin_interest_daily_rate=margin_interest_daily_rate,
        intraday_credit_limit=intraday_credit_limit,
        margin_buffer_ratio=margin_buffer_ratio,
        long_maintenance_margin_ratio=long_maintenance_margin_ratio,
        short_maintenance_margin_ratio=short_maintenance_margin_ratio,
        house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
        short_borrow_daily_rate=short_borrow_daily_rate,
        short_borrow_rate_tiers=short_borrow_rate_tiers,
    )


def _make_order(
    *,
    order_id: str,
    trade_date: str,
    symbol: str,
    side: ExecutionSide,
    quantity: float,
    order_type: OrderType = OrderType.MARKET,
    tif: TimeInForce = TimeInForce.DAY,
    limit_price: float | None = None,
    cancel_target_order_id: str | None = None,
    replace_target_order_id: str | None = None,
    modify_target_order_id: str | None = None,
    metadata: dict[str, object] | None = None,
) -> Order:
    return Order(
        order_id=order_id,
        trade_date=trade_date,
        symbol=symbol,
        side=side,
        quantity=quantity,
        order_type=order_type,
        tif=tif,
        limit_price=limit_price,
        cancel_target_order_id=cancel_target_order_id,
        replace_target_order_id=replace_target_order_id,
        modify_target_order_id=modify_target_order_id,
        reason="unit_test",
        metadata=metadata or {},
    )


def test_long_only_next_open_execution_policy_applies_costs() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03"), pd.Timestamp("2024-01-04")],
                        "open": [10.0, 11.0, 9.0],
                        "volume": [1000, 1000, 1000],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(order_id="buy-1", trade_date="2024-01-02", symbol="AAA.SZ", side=ExecutionSide.BUY, quantity=100.0),
        _make_order(order_id="sell-1", trade_date="2024-01-03", symbol="AAA.SZ", side=ExecutionSide.SELL, quantity=100.0),
    )

    result = LongOnlyNextOpenExecutionPolicy(
        commission_rate=0.001,
        stamp_duty_rate=0.001,
        slippage_bps=10,
    ).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(),
    )
    fills = result.fills

    assert [fill.trade_date for fill in fills] == ["2024-01-03", "2024-01-04"]
    assert result.rejections == ()
    assert fills[0].price == pytest.approx(11.011)
    assert fills[0].gross_amount == pytest.approx(1101.1)
    assert fills[0].fees == pytest.approx(1.1011)
    assert fills[0].taxes == pytest.approx(0.0)
    assert fills[1].price == pytest.approx(8.991)
    assert fills[1].taxes == pytest.approx(0.8991)


def test_long_only_next_open_execution_policy_applies_min_commission() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                        "open": [10.0, 10.0],
                        "volume": [1000, 1000],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03")),
    )
    orders = (
        _make_order(order_id="buy-1", trade_date="2024-01-02", symbol="AAA.SZ", side=ExecutionSide.BUY, quantity=10.0),
    )

    result = LongOnlyNextOpenExecutionPolicy(
        commission_rate=0.0003,
        min_commission=5.0,
        lot_size=1,
    ).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=200.0),
    )

    assert result.rejections == ()
    assert result.fills[0].gross_amount == pytest.approx(100.0)
    assert result.fills[0].fees == pytest.approx(5.0)


def test_long_only_execution_policy_can_sell_on_signal_close() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 11.0, 7.0],
                        "close": [10.5, 13.0, 8.0],
                        "volume": [1000, 1000, 1000],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(order_id="buy-1", trade_date="2024-01-02", symbol="AAA.SZ", side=ExecutionSide.BUY, quantity=100.0),
        _make_order(order_id="sell-1", trade_date="2024-01-03", symbol="AAA.SZ", side=ExecutionSide.SELL, quantity=100.0),
    )

    result = LongOnlyNextOpenExecutionPolicy(
        lot_size=1,
        sell_timing="signal_close",
        buy_price_col=None,
        sell_price_col=None,
    ).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(),
    )

    fills = result.fills
    assert [(fill.order_id, fill.trade_date, fill.price) for fill in fills] == [
        ("buy-1", "2024-01-03", 11.0),
        ("sell-1", "2024-01-03", 13.0),
    ]
    assert result.rejections == ()
    assert fills[1].metadata["execution_timing"] == "signal_close"
    assert fills[1].metadata["reference_price_source"] == "close"


def test_long_only_signal_close_sell_requires_signal_day_bar() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-03")],
                        "open": [7.0],
                        "close": [8.0],
                        "volume": [1000],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03")),
    )
    orders = (
        _make_order(
            order_id="sell-missing-signal-day",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.SELL,
            quantity=100.0,
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(
        lot_size=1,
        sell_timing="signal_close",
        sell_price_col=None,
    ).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(),
    )

    assert result.fills == ()
    assert [item.reason_code for item in result.rejections] == ["no_next_bar"]


def test_long_only_next_open_execution_policy_skips_untradable_or_missing_next_bar() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "BBB.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                        "open": [10.0, 10.5],
                        "volume": [1000, 0],
                    }
                ),
                "CCC.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-03")],
                        "open": [9.0],
                        "volume": [1000],
                    }
                ),
                "DDD.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                        "open": [7.0, 7.2],
                        "volume": [1000, 1000],
                        "is_limit_up": [False, True],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03")),
    )
    orders = (
        _make_order(order_id="bbb", trade_date="2024-01-02", symbol="BBB.SZ", side=ExecutionSide.BUY, quantity=100.0),
        _make_order(order_id="ccc", trade_date="2024-01-03", symbol="CCC.SZ", side=ExecutionSide.BUY, quantity=100.0),
        _make_order(order_id="ddd", trade_date="2024-01-02", symbol="DDD.SZ", side=ExecutionSide.BUY, quantity=100.0),
    )

    result = LongOnlyNextOpenExecutionPolicy().simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(),
    )
    assert result.fills == ()
    assert [item.reason_code for item in result.rejections] == ["no_volume", "limit_up", "no_next_bar"]
    assert [item.stage for item in result.rejections] == ["execution", "execution", "execution"]


def test_long_only_next_open_execution_policy_partial_fills_when_cash_is_insufficient() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                        "open": [1.0, 1.0],
                        "volume": [10_000.0, 10_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03")),
    )
    run_spec = RunSpec(
        start_date="2024-01-02",
        end_date="2024-01-03",
        universe=("AAA.SZ",),
        benchmark=None,
        frequency=Frequency.DAILY,
        execution_timing=ExecutionTiming.NEXT_OPEN,
        initial_cash=1_000.0,
    )
    orders = (
        _make_order(order_id="buy-partial", trade_date="2024-01-02", symbol="AAA.SZ", side=ExecutionSide.BUY, quantity=1000.0),
    )

    result = LongOnlyNextOpenExecutionPolicy(
        commission_rate=0.1,
        lot_size=1,
    ).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=run_spec,
    )

    assert len(result.fills) == 1
    assert result.fills[0].quantity == pytest.approx(909.0)
    assert result.fills[0].metadata["partial_fill"] is True
    assert result.fills[0].metadata["unfilled_quantity"] == pytest.approx(91.0)
    assert [item.reason_code for item in result.rejections] == ["partial_fill_cash_limit"]


def test_long_only_next_open_execution_policy_partial_fills_when_volume_is_capped() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03"), pd.Timestamp("2024-01-04")],
                        "open": [10.0, 10.0, 20.0],
                        "volume": [1000.0, 20.0, 10.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    run_spec = RunSpec(
        start_date="2024-01-02",
        end_date="2024-01-04",
        universe=("AAA.SZ",),
        benchmark=None,
        frequency=Frequency.DAILY,
        execution_timing=ExecutionTiming.NEXT_OPEN,
        initial_cash=100.0,
    )
    orders = (
        _make_order(order_id="buy-cap", trade_date="2024-01-02", symbol="AAA.SZ", side=ExecutionSide.BUY, quantity=10.0),
        _make_order(order_id="sell-cap", trade_date="2024-01-03", symbol="AAA.SZ", side=ExecutionSide.SELL, quantity=10.0),
    )

    result = LongOnlyNextOpenExecutionPolicy(
        lot_size=1,
        max_volume_fraction=0.5,
    ).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=run_spec,
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [("buy-cap", 10.0), ("sell-cap", 5.0)]
    assert [item.reason_code for item in result.rejections] == ["partial_fill_volume_cap"]


def test_long_only_next_open_execution_policy_shares_bar_liquidity_across_same_bar_queue() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                        "open": [10.0, 10.0],
                        "volume": [1000.0, 10.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03")),
    )
    run_spec = RunSpec(
        start_date="2024-01-02",
        end_date="2024-01-03",
        universe=("AAA.SZ",),
        benchmark=None,
        frequency=Frequency.DAILY,
        execution_timing=ExecutionTiming.NEXT_OPEN,
        initial_cash=100.0,
    )
    orders = (
        _make_order(
            order_id="buy-q1",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=3.0,
            metadata={"order_sequence": 1},
        ),
        _make_order(
            order_id="buy-q2",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=3.0,
            metadata={"order_sequence": 2},
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1, max_volume_fraction=0.5).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=run_spec,
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [("buy-q1", 3.0), ("buy-q2", 2.0)]
    assert result.fills[0].metadata["bar_liquidity_before"] == pytest.approx(5.0)
    assert result.fills[0].metadata["bar_liquidity_after"] == pytest.approx(2.0)
    assert result.fills[1].metadata["bar_liquidity_before"] == pytest.approx(2.0)
    assert result.fills[1].metadata["bar_liquidity_after"] == pytest.approx(0.0)
    assert [item.reason_code for item in result.rejections] == ["partial_fill_volume_cap"]


def test_long_only_next_open_execution_policy_can_disable_volume_capacity_limit() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                        "open": [10.0, 10.0],
                        "volume": [1000.0, 10.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03")),
    )
    run_spec = RunSpec(
        start_date="2024-01-02",
        end_date="2024-01-03",
        universe=("AAA.SZ",),
        benchmark=None,
        frequency=Frequency.DAILY,
        execution_timing=ExecutionTiming.NEXT_OPEN,
        initial_cash=100.0,
    )
    orders = (
        _make_order(order_id="buy-no-cap", trade_date="2024-01-02", symbol="AAA.SZ", side=ExecutionSide.BUY, quantity=10.0),
    )

    result = LongOnlyNextOpenExecutionPolicy(
        lot_size=1,
        volume_limit_enabled=False,
        max_volume_fraction=0.01,
    ).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=run_spec,
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [("buy-no-cap", 10.0)]
    assert result.fills[0].metadata["liquidity_pool"] == "unbounded"
    assert result.fills[0].metadata["bar_liquidity_before"] is None
    assert result.fills[0].metadata["bar_liquidity_after"] is None
    assert result.rejections == ()


def test_long_only_execution_policy_passes_grid_metadata_to_fill() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                        "open": [10.0, 10.0],
                        "volume": [1000.0, 1000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03")),
    )
    orders = (
        _make_order(
            order_id="grid-add",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=10.0,
            metadata={
                "grid_action": "add",
                "grid_add_count_before": 0,
                "grid_add_count_after": 1,
            },
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=1_000.0),
    )

    assert len(result.fills) == 1
    assert result.fills[0].metadata["grid_action"] == "add"
    assert result.fills[0].metadata["grid_add_count_after"] == 1


def test_long_only_next_open_execution_policy_uses_side_specific_orderbook_pools() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-01"),
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0, 10.0],
                        "volume": [1000.0, 1000.0, 3.0, 3.0],
                        "ask_volume": [1000.0, 1000.0, 3.0, 3.0],
                        "bid_volume": [1000.0, 1000.0, 3.0, 3.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04")),
    )
    run_spec = RunSpec(
        start_date="2024-01-02",
        end_date="2024-01-04",
        universe=("AAA.SZ",),
        benchmark=None,
        frequency=Frequency.DAILY,
        execution_timing=ExecutionTiming.NEXT_OPEN,
        initial_cash=100.0,
    )
    orders = (
        _make_order(order_id="buy-seed", trade_date="2024-01-01", symbol="AAA.SZ", side=ExecutionSide.BUY, quantity=5.0),
        _make_order(
            order_id="sell-side-book",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.SELL,
            quantity=3.0,
            metadata={"order_sequence": 1},
        ),
        _make_order(
            order_id="rebuy-side-book",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=3.0,
            metadata={"order_sequence": 2},
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=run_spec,
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [
        ("buy-seed", 5.0),
        ("sell-side-book", 3.0),
        ("rebuy-side-book", 3.0),
    ]
    assert result.rejections == ()
    assert result.fills[1].metadata["liquidity_pool"] == "bid_volume"
    assert result.fills[2].metadata["liquidity_pool"] == "ask_volume"
    assert result.fills[1].metadata["bar_liquidity_before"] == pytest.approx(3.0)
    assert result.fills[2].metadata["bar_liquidity_before"] == pytest.approx(3.0)


def test_long_only_next_open_execution_policy_uses_bid_ask_prices_for_execution_reference() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "ask_price": [10.0, 10.2, 10.4],
                        "bid_price": [10.0, 9.8, 10.1],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(order_id="buy-book-price", trade_date="2024-01-02", symbol="AAA.SZ", side=ExecutionSide.BUY, quantity=10.0),
        _make_order(order_id="sell-book-price", trade_date="2024-01-03", symbol="AAA.SZ", side=ExecutionSide.SELL, quantity=10.0),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=200.0),
    )

    assert [(fill.order_id, fill.price) for fill in result.fills] == [
        ("buy-book-price", pytest.approx(10.2)),
        ("sell-book-price", pytest.approx(10.1)),
    ]
    assert result.fills[0].metadata["reference_price_source"] == "ask_price"
    assert result.fills[1].metadata["reference_price_source"] == "bid_price"


def test_long_only_next_open_execution_policy_rolls_gtc_limit_until_price_crosses() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "ask_price": [10.0, 10.5, 9.5],
                        "bid_price": [10.0, 9.9, 9.3],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(
            order_id="buy-gtc-cross",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=10.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.0,
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=200.0),
    )

    assert [(fill.order_id, fill.trade_date, fill.quantity, fill.price, fill.fill_id) for fill in result.fills] == [
        ("buy-gtc-cross", "2024-01-04", 10.0, pytest.approx(9.5), "buy-gtc-cross:fill:2"),
    ]
    assert result.rejections == ()
    assert result.fills[0].metadata["execution_attempt_index"] == 2
    assert result.fills[0].metadata["execution_attempt_count"] == 2
    assert result.fills[0].metadata["attempted_execution_dates"] == ("2024-01-03", "2024-01-04")
    assert result.fills[0].metadata["limit_price"] == pytest.approx(10.0)


def test_long_only_next_open_execution_policy_rolls_gtc_limit_residual_across_bars() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "ask_price": [10.0, 9.8, 9.7],
                        "bid_price": [10.0, 9.6, 9.5],
                        "volume": [1_000.0, 3.0, 3.0],
                        "ask_volume": [1_000.0, 3.0, 3.0],
                        "bid_volume": [1_000.0, 3.0, 3.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(
            order_id="buy-gtc-queue",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=5.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.0,
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=200.0),
    )

    assert [(fill.fill_id, fill.trade_date, fill.quantity) for fill in result.fills] == [
        ("buy-gtc-queue:fill:1", "2024-01-03", 3.0),
        ("buy-gtc-queue:fill:2", "2024-01-04", 2.0),
    ]
    assert result.rejections == ()
    assert result.fills[0].metadata["attempted_execution_dates"] == ("2024-01-03",)
    assert result.fills[1].metadata["attempted_execution_dates"] == ("2024-01-03", "2024-01-04")
    assert result.fills[1].metadata["execution_attempt_index"] == 2
    assert result.fills[1].metadata["bar_liquidity_before"] == pytest.approx(3.0)
    assert result.fills[1].metadata["bar_liquidity_after"] == pytest.approx(1.0)


def test_long_only_next_open_execution_policy_preserves_resting_gtc_priority_on_later_bar() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "ask_price": [10.0, 10.8, 10.0],
                        "bid_price": [10.0, 9.8, 9.8],
                        "volume": [1_000.0, 10.0, 5.0],
                        "ask_volume": [1_000.0, 10.0, 5.0],
                        "bid_volume": [1_000.0, 10.0, 5.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(
            order_id="buy-gtc-resting",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=4.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.5,
        ),
        _make_order(
            order_id="buy-day-new",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=4.0,
            metadata={"order_sequence": 0},
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=200.0),
    )

    assert [(fill.order_id, fill.trade_date, fill.quantity) for fill in result.fills] == [
        ("buy-gtc-resting", "2024-01-04", 4.0),
        ("buy-day-new", "2024-01-04", 1.0),
    ]
    assert [item.reason_code for item in result.rejections] == ["partial_fill_volume_cap"]
    assert result.fills[0].metadata["execution_attempt_index"] == 2
    assert result.fills[0].metadata["priority_trade_date"] == "2024-01-02"
    assert result.fills[0].metadata["resting_bar_count_before_attempt"] == 1
    assert result.fills[1].metadata["priority_trade_date"] == "2024-01-03"
    assert result.fills[1].metadata["bar_liquidity_before"] == pytest.approx(1.0)


def test_long_only_next_open_execution_policy_expires_ioc_limit_when_not_marketable() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                        "open": [10.0, 10.0],
                        "ask_price": [10.0, 10.5],
                        "bid_price": [10.0, 9.5],
                        "volume": [1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03")),
    )
    orders = (
        _make_order(
            order_id="buy-ioc-expire",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=10.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.IOC,
            limit_price=10.0,
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=200.0),
    )

    assert result.fills == ()
    assert [item.reason_code for item in result.rejections] == ["ioc_expired"]
    assert result.rejections[0].metadata["observed_price"] == pytest.approx(10.5)
    assert result.rejections[0].metadata["reference_price_source"] == "ask_price"


def test_long_only_next_open_execution_policy_consumes_multi_level_depth_with_vwap_fill() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                        "open": [10.0, 10.0],
                        "ask_price_1": [10.0, 10.0],
                        "ask_volume_1": [1_000.0, 3.0],
                        "ask_price_2": [10.0, 10.5],
                        "ask_volume_2": [1_000.0, 3.0],
                        "bid_price_1": [10.0, 9.8],
                        "bid_volume_1": [1_000.0, 10.0],
                        "volume": [1_000.0, 10.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03")),
    )
    orders = (
        _make_order(order_id="buy-depth-vwap", trade_date="2024-01-02", symbol="AAA.SZ", side=ExecutionSide.BUY, quantity=5.0),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=1_000.0),
    )

    assert result.rejections == ()
    assert [(fill.order_id, fill.quantity, fill.price) for fill in result.fills] == [
        ("buy-depth-vwap", 5.0, pytest.approx(10.2)),
    ]
    assert result.fills[0].metadata["liquidity_pool"] == "ask_depth"
    assert result.fills[0].metadata["reference_price_source"] == "ask_price_1"
    assert result.fills[0].metadata["bar_liquidity_before"] == pytest.approx(6.0)
    assert result.fills[0].metadata["bar_liquidity_after"] == pytest.approx(1.0)
    assert len(result.fills[0].metadata["depth_levels_consumed"]) == 2


def test_long_only_next_open_execution_policy_reprices_same_bar_queue_across_depth_levels() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                        "open": [10.0, 10.0],
                        "ask_price_1": [10.0, 10.0],
                        "ask_volume_1": [1_000.0, 2.0],
                        "ask_price_2": [10.0, 10.5],
                        "ask_volume_2": [1_000.0, 4.0],
                        "bid_price_1": [10.0, 9.8],
                        "bid_volume_1": [1_000.0, 10.0],
                        "volume": [1_000.0, 10.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03")),
    )
    orders = (
        _make_order(
            order_id="buy-depth-q1",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=3.0,
            metadata={"order_sequence": 1},
        ),
        _make_order(
            order_id="buy-depth-q2",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=3.0,
            metadata={"order_sequence": 2},
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=1_000.0),
    )

    assert result.rejections == ()
    assert [(fill.order_id, fill.quantity, fill.price) for fill in result.fills] == [
        ("buy-depth-q1", 3.0, pytest.approx((2.0 * 10.0 + 1.0 * 10.5) / 3.0)),
        ("buy-depth-q2", 3.0, pytest.approx(10.5)),
    ]
    assert result.fills[0].metadata["bar_liquidity_before"] == pytest.approx(6.0)
    assert result.fills[0].metadata["bar_liquidity_after"] == pytest.approx(3.0)
    assert result.fills[1].metadata["bar_liquidity_before"] == pytest.approx(3.0)
    assert result.fills[1].metadata["reference_price_source"] == "ask_price_2"
    assert result.fills[1].metadata["bar_liquidity_after"] == pytest.approx(0.0)


def test_long_only_next_open_execution_policy_rejects_fok_when_full_size_is_unavailable() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                        "open": [10.0, 10.0],
                        "ask_price_1": [10.0, 10.0],
                        "ask_volume_1": [1_000.0, 3.0],
                        "ask_price_2": [10.0, 10.1],
                        "ask_volume_2": [1_000.0, 1.0],
                        "bid_price_1": [10.0, 9.8],
                        "bid_volume_1": [1_000.0, 10.0],
                        "volume": [1_000.0, 10.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03")),
    )
    orders = (
        _make_order(
            order_id="buy-fok-depth",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=5.0,
            tif=TimeInForce.FOK,
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=1_000.0),
    )

    assert result.fills == ()
    assert [item.reason_code for item in result.rejections] == ["fok_expired"]
    assert result.rejections[0].metadata["max_fillable_quantity"] == pytest.approx(4.0)


def test_long_only_next_open_execution_policy_replaces_pending_gtc_limit() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                            pd.Timestamp("2024-01-05"),
                        ],
                        "open": [10.0, 10.0, 10.0, 10.0],
                        "ask_price": [10.0, 10.5, 10.6, 10.4],
                        "bid_price": [10.0, 9.8, 9.8, 10.2],
                        "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05")),
    )
    orders = (
        _make_order(
            order_id="buy-gtc-old",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=10.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.0,
        ),
        _make_order(
            order_id="buy-gtc-new",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=10.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.5,
            replace_target_order_id="buy-gtc-old",
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=1_000.0),
    )

    assert [(fill.order_id, fill.trade_date, fill.quantity, fill.fill_id) for fill in result.fills] == [
        ("buy-gtc-new", "2024-01-05", 10.0, "buy-gtc-new:fill:2"),
    ]
    assert [event.event_type for event in result.events] == ["replace_acknowledged"]
    assert result.events[0].order_id == "buy-gtc-new"
    assert result.events[0].metadata["target_order_id"] == "buy-gtc-old"
    assert result.events[0].metadata["lineage_path"] == ("buy-gtc-old", "buy-gtc-new")
    assert [item.reason_code for item in result.rejections] == ["order_replaced"]
    assert result.rejections[0].order_id == "buy-gtc-old"
    assert result.rejections[0].metadata["replacement_order_id"] == "buy-gtc-new"
    assert result.rejections[0].metadata["remaining_order_quantity"] == pytest.approx(10.0)
    assert result.rejections[0].metadata["control_lineage_path"] == ("buy-gtc-old", "buy-gtc-new")
    assert result.fills[0].metadata["lineage_root_order_id"] == "buy-gtc-old"
    assert result.fills[0].metadata["lineage_parent_order_id"] == "buy-gtc-old"
    assert result.fills[0].metadata["lineage_path"] == ("buy-gtc-old", "buy-gtc-new")


def test_long_only_next_open_execution_policy_keeps_replace_lineage_chain() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                            pd.Timestamp("2024-01-05"),
                            pd.Timestamp("2024-01-06"),
                        ],
                        "open": [10.0, 10.0, 10.0, 10.0, 10.0],
                        "ask_price": [10.0, 10.6, 10.7, 10.6, 10.4],
                        "bid_price": [10.0, 9.8, 9.8, 9.8, 10.2],
                        "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0, 1_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-06")),
    )
    orders = (
        _make_order(
            order_id="buy-gtc-root",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=10.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.0,
        ),
        _make_order(
            order_id="buy-gtc-mid",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=10.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.2,
            replace_target_order_id="buy-gtc-root",
        ),
        _make_order(
            order_id="buy-gtc-leaf",
            trade_date="2024-01-04",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=10.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.5,
            replace_target_order_id="buy-gtc-mid",
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=1_000.0),
    )

    assert [event.order_id for event in result.events] == ["buy-gtc-mid", "buy-gtc-leaf"]
    assert [event.event_type for event in result.events] == ["replace_acknowledged", "replace_acknowledged"]
    assert result.events[1].metadata["lineage_path"] == ("buy-gtc-root", "buy-gtc-mid", "buy-gtc-leaf")
    assert [item.order_id for item in result.rejections] == ["buy-gtc-root", "buy-gtc-mid"]
    assert result.rejections[1].metadata["control_lineage_path"] == ("buy-gtc-root", "buy-gtc-mid", "buy-gtc-leaf")
    assert result.fills[0].order_id == "buy-gtc-leaf"
    assert result.fills[0].metadata["lineage_root_order_id"] == "buy-gtc-root"
    assert result.fills[0].metadata["lineage_parent_order_id"] == "buy-gtc-mid"
    assert result.fills[0].metadata["lineage_path"] == ("buy-gtc-root", "buy-gtc-mid", "buy-gtc-leaf")


def test_long_only_next_open_execution_policy_modifies_pending_gtc_in_place() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "ask_price": [10.0, 9.8, 10.1],
                        "bid_price": [10.0, 9.6, 9.9],
                        "volume": [1_000.0, 3.0, 10.0],
                        "ask_volume": [1_000.0, 3.0, 10.0],
                        "bid_volume": [1_000.0, 3.0, 10.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(
            order_id="buy-gtc-target",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=10.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.0,
        ),
        _make_order(
            order_id="modify-buy-gtc",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=8.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.2,
            modify_target_order_id="buy-gtc-target",
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=200.0),
    )

    assert [(fill.order_id, fill.fill_id, fill.trade_date, fill.quantity) for fill in result.fills] == [
        ("buy-gtc-target", "buy-gtc-target:fill:1", "2024-01-03", 3.0),
        ("buy-gtc-target", "buy-gtc-target:fill:2", "2024-01-04", 5.0),
    ]
    assert [event.event_type for event in result.events] == ["modify_acknowledged"]
    assert result.events[0].order_id == "modify-buy-gtc"
    assert result.events[0].metadata["target_order_id"] == "buy-gtc-target"
    assert result.events[0].metadata["previous_requested_quantity"] == pytest.approx(10.0)
    assert result.events[0].metadata["new_requested_quantity"] == pytest.approx(8.0)
    assert result.events[0].metadata["modify_priority_preserved"] is True
    assert result.rejections == ()
    assert result.fills[1].metadata["active_modify_action_order_id"] == "modify-buy-gtc"
    assert result.fills[1].metadata["modify_revision_index"] == 1
    assert result.fills[1].metadata["modify_revision_count"] == 1
    assert result.fills[1].metadata["priority_trade_date"] == "2024-01-02"
    assert result.fills[1].metadata["initial_order_requested_quantity"] == pytest.approx(10.0)
    assert result.fills[1].metadata["order_requested_quantity"] == pytest.approx(8.0)
    assert result.fills[1].metadata["filled_quantity"] == pytest.approx(5.0)


def test_long_only_next_open_execution_policy_tracks_multiple_modify_revisions_before_cancel() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                            pd.Timestamp("2024-01-05"),
                            pd.Timestamp("2024-01-06"),
                        ],
                        "open": [10.0, 10.0, 10.15, 10.25, 10.4],
                        "ask_price": [10.0, 10.0, 10.15, 10.25, 10.4],
                        "bid_price": [10.0, 9.9, 10.0, 10.1, 10.2],
                        "volume": [1_000.0, 4.0, 3.0, 1.0, 10.0],
                        "ask_volume": [1_000.0, 4.0, 3.0, 1.0, 10.0],
                        "bid_volume": [1_000.0, 4.0, 3.0, 1.0, 10.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-06")),
    )
    orders = (
        _make_order(
            order_id="buy-gtc-target",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=12.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.0,
            metadata={"order_sequence": 1},
        ),
        _make_order(
            order_id="modify-buy-gtc-1",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=11.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.2,
            modify_target_order_id="buy-gtc-target",
            metadata={"order_sequence": 2},
        ),
        _make_order(
            order_id="modify-buy-gtc-2",
            trade_date="2024-01-04",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=9.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.3,
            modify_target_order_id="buy-gtc-target",
            metadata={"order_sequence": 3},
        ),
        _make_order(
            order_id="cancel-buy-gtc",
            trade_date="2024-01-05",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=0.0,
            cancel_target_order_id="buy-gtc-target",
            metadata={"order_sequence": 4},
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=200.0),
    )

    assert [(fill.order_id, fill.trade_date, fill.quantity) for fill in result.fills] == [
        ("buy-gtc-target", "2024-01-03", 4.0),
        ("buy-gtc-target", "2024-01-04", 3.0),
        ("buy-gtc-target", "2024-01-05", 1.0),
    ]
    assert [event.event_type for event in result.events] == [
        "modify_acknowledged",
        "modify_acknowledged",
        "cancel_acknowledged",
    ]
    assert [item.reason_code for item in result.rejections] == ["order_cancelled"]
    assert result.events[0].metadata["queue_sequence"] == 2
    assert result.events[0].metadata["modify_revision_index"] == 1
    assert result.events[0].metadata["modify_quantity_delta"] == pytest.approx(-1.0)
    assert result.events[1].metadata["queue_sequence"] == 3
    assert result.events[1].metadata["modify_revision_index"] == 2
    assert result.events[1].metadata["modify_limit_price_delta"] == pytest.approx(0.1)
    assert result.fills[1].metadata["active_modify_action_order_id"] == "modify-buy-gtc-1"
    assert result.fills[1].metadata["modify_revision_index"] == 1
    assert result.fills[2].metadata["active_modify_action_order_id"] == "modify-buy-gtc-2"
    assert result.fills[2].metadata["modify_revision_index"] == 2
    assert result.fills[2].metadata["order_requested_quantity"] == pytest.approx(9.0)
    cancel_event = result.events[2]
    assert cancel_event.metadata["queue_sequence"] == 4
    assert cancel_event.metadata["control_action_sequence"] == 4
    assert cancel_event.metadata["target_requested_quantity"] == pytest.approx(9.0)
    assert cancel_event.metadata["remaining_target_quantity"] == pytest.approx(1.0)
    cancel_rejection = result.rejections[0]
    assert cancel_rejection.metadata["control_action_sequence"] == 4
    assert cancel_rejection.metadata["order_requested_quantity"] == pytest.approx(9.0)
    assert cancel_rejection.metadata["remaining_order_quantity"] == pytest.approx(1.0)


def test_long_only_next_open_execution_policy_applies_same_day_modify_before_replace_terminal_state() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                            pd.Timestamp("2024-01-05"),
                        ],
                        "open": [10.0, 10.0, 10.0, 10.0],
                        "ask_price": [10.0, 10.6, 10.2, 10.4],
                        "bid_price": [10.0, 9.8, 10.0, 10.1],
                        "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05")),
    )
    orders = (
        _make_order(
            order_id="buy-gtc-root",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=10.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.0,
            metadata={"order_sequence": 1},
        ),
        _make_order(
            order_id="modify-buy-gtc-root",
            trade_date="2024-01-04",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=8.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.25,
            modify_target_order_id="buy-gtc-root",
            metadata={"order_sequence": 2},
        ),
        _make_order(
            order_id="buy-gtc-replacement",
            trade_date="2024-01-04",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=7.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.5,
            replace_target_order_id="buy-gtc-root",
            metadata={"order_sequence": 3},
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=200.0),
    )

    assert [event.event_type for event in result.events] == [
        "modify_acknowledged",
        "replace_acknowledged",
    ]
    modify_event, replace_event = result.events
    assert modify_event.metadata["target_lineage_path"] == ("buy-gtc-root",)
    assert replace_event.order_id == "buy-gtc-replacement"
    assert replace_event.metadata["target_requested_quantity"] == pytest.approx(8.0)
    assert replace_event.metadata["remaining_target_quantity"] == pytest.approx(8.0)
    assert replace_event.metadata["control_action_sequence"] == 3
    assert replace_event.metadata["target_priority_trade_date"] == "2024-01-02"
    assert replace_event.metadata["target_priority_sequence"] == 1
    assert replace_event.metadata["control_priority_trade_date"] == "2024-01-04"
    assert replace_event.metadata["control_priority_sequence"] == 3
    assert replace_event.metadata["control_priority_origin_order_id"] == "buy-gtc-replacement"
    assert replace_event.metadata["control_priority_origin_kind"] == "replacement_submission"
    assert [item.reason_code for item in result.rejections] == ["order_replaced"]
    assert result.rejections[0].metadata["order_requested_quantity"] == pytest.approx(8.0)
    assert result.rejections[0].metadata["remaining_order_quantity"] == pytest.approx(8.0)
    assert result.rejections[0].metadata["target_priority_trade_date"] == "2024-01-02"
    assert result.rejections[0].metadata["control_priority_trade_date"] == "2024-01-04"
    assert [(fill.order_id, fill.trade_date, fill.quantity) for fill in result.fills] == [
        ("buy-gtc-replacement", "2024-01-05", 7.0),
    ]
    assert result.fills[0].metadata["lineage_path"] == ("buy-gtc-root", "buy-gtc-replacement")


@pytest.mark.parametrize(
    ("policy", "initial_cash"),
    (
        (LongOnlyNextOpenExecutionPolicy(lot_size=1), 200.0),
        (LongShortNextOpenExecutionPolicy(lot_size=1), 200.0),
    ),
    ids=("long_only", "long_short"),
)
def test_pending_gtc_replace_uses_lineage_total_residual_quantity(policy, initial_cash: float) -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                            pd.Timestamp("2024-01-05"),
                            pd.Timestamp("2024-01-06"),
                        ],
                        "open": [10.0, 10.0, 10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0, 10.0, 10.0],
                        "ask_price": [10.0, 10.0, 10.6, 10.0, 10.0],
                        "bid_price": [10.0, 9.8, 9.8, 9.8, 9.8],
                        "volume": [1_000.0, 3.0, 1_000.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 3.0, 1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 3.0, 1_000.0, 1_000.0, 1_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-06")),
    )
    orders = (
        _make_order(
            order_id="buy-gtc-root",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=10.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.0,
            metadata={"order_sequence": 1},
        ),
        _make_order(
            order_id="buy-gtc-leaf",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=8.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.5,
            replace_target_order_id="buy-gtc-root",
            metadata={"order_sequence": 2},
        ),
    )

    result = policy.simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=initial_cash),
    )

    assert [event.event_type for event in result.events] == ["replace_acknowledged"]
    replace_event = result.events[0]
    assert replace_event.order_id == "buy-gtc-leaf"
    assert replace_event.metadata["target_requested_quantity"] == pytest.approx(10.0)
    assert replace_event.metadata["lineage_requested_quantity"] == pytest.approx(10.0)
    assert replace_event.metadata["filled_quantity_total"] == pytest.approx(3.0)
    assert replace_event.metadata["remaining_target_quantity"] == pytest.approx(7.0)
    assert replace_event.metadata["lineage_filled_quantity_total"] == pytest.approx(3.0)
    assert replace_event.metadata["lineage_remaining_quantity"] == pytest.approx(7.0)
    assert replace_event.metadata["replacement_requested_quantity"] == pytest.approx(8.0)
    assert replace_event.metadata["replacement_remaining_quantity"] == pytest.approx(5.0)

    assert [(fill.order_id, fill.trade_date, fill.quantity) for fill in result.fills] == [
        ("buy-gtc-root", "2024-01-03", 3.0),
        ("buy-gtc-leaf", "2024-01-05", 5.0),
    ]
    assert result.fills[0].metadata["lineage_filled_quantity_after"] == pytest.approx(3.0)
    assert result.fills[0].metadata["lineage_remaining_quantity_after"] == pytest.approx(7.0)
    assert result.fills[1].metadata["lineage_filled_quantity_before"] == pytest.approx(3.0)
    assert result.fills[1].metadata["lineage_remaining_quantity_before"] == pytest.approx(5.0)
    assert result.fills[1].metadata["lineage_filled_quantity_after"] == pytest.approx(8.0)
    assert result.fills[1].metadata["lineage_remaining_quantity_after"] == pytest.approx(0.0)

    assert [item.reason_code for item in result.rejections] == ["order_replaced"]
    replace_rejection = result.rejections[0]
    assert replace_rejection.metadata["remaining_order_quantity"] == pytest.approx(7.0)
    assert replace_rejection.metadata["lineage_remaining_quantity"] == pytest.approx(7.0)
    assert replace_rejection.metadata["replacement_requested_quantity"] == pytest.approx(8.0)
    assert replace_rejection.metadata["replacement_remaining_quantity"] == pytest.approx(5.0)


def test_long_only_next_open_execution_policy_modifies_replacement_leaf_against_lineage_total_residual() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                            pd.Timestamp("2024-01-05"),
                            pd.Timestamp("2024-01-06"),
                        ],
                        "open": [10.0, 10.0, 10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0, 10.0, 10.0],
                        "ask_price": [10.0, 10.0, 10.0, 10.6, 10.0],
                        "bid_price": [10.0, 9.8, 9.8, 9.8, 9.8],
                        "volume": [1_000.0, 3.0, 2.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 3.0, 2.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 3.0, 2.0, 1_000.0, 1_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-06")),
    )
    orders = (
        _make_order(
            order_id="buy-gtc-root",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=10.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.0,
            metadata={"order_sequence": 1},
        ),
        _make_order(
            order_id="buy-gtc-leaf",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=9.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.0,
            replace_target_order_id="buy-gtc-root",
            metadata={"order_sequence": 2},
        ),
        _make_order(
            order_id="modify-buy-gtc-leaf",
            trade_date="2024-01-04",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=8.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.0,
            modify_target_order_id="buy-gtc-leaf",
            metadata={"order_sequence": 3},
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=200.0),
    )

    assert [event.event_type for event in result.events] == [
        "replace_acknowledged",
        "modify_acknowledged",
    ]
    assert [(fill.order_id, fill.trade_date, fill.quantity) for fill in result.fills] == [
        ("buy-gtc-root", "2024-01-03", 3.0),
        ("buy-gtc-leaf", "2024-01-04", 2.0),
        ("buy-gtc-leaf", "2024-01-06", 3.0),
    ]
    assert result.fills[1].metadata["lineage_filled_quantity_before"] == pytest.approx(3.0)
    assert result.fills[1].metadata["lineage_remaining_quantity_before"] == pytest.approx(6.0)
    assert result.fills[1].metadata["lineage_filled_quantity_after"] == pytest.approx(5.0)
    assert result.fills[1].metadata["lineage_remaining_quantity_after"] == pytest.approx(4.0)
    assert result.fills[2].metadata["active_modify_action_order_id"] == "modify-buy-gtc-leaf"
    assert result.fills[2].metadata["order_requested_quantity"] == pytest.approx(8.0)
    assert result.fills[2].metadata["lineage_filled_quantity_before"] == pytest.approx(5.0)
    assert result.fills[2].metadata["lineage_remaining_quantity_before"] == pytest.approx(3.0)
    assert result.fills[2].metadata["lineage_filled_quantity_after"] == pytest.approx(8.0)
    assert result.fills[2].metadata["lineage_remaining_quantity_after"] == pytest.approx(0.0)
    assert [item.reason_code for item in result.rejections] == ["order_replaced"]
    assert result.rejections[0].metadata["replacement_remaining_quantity"] == pytest.approx(6.0)


def test_long_only_next_open_execution_policy_cancels_replacement_leaf_against_lineage_total_residual() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                            pd.Timestamp("2024-01-05"),
                        ],
                        "open": [10.0, 10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0, 10.0],
                        "ask_price": [10.0, 10.0, 10.6, 10.6],
                        "bid_price": [10.0, 9.8, 9.8, 9.8],
                        "volume": [1_000.0, 3.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 3.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 3.0, 1_000.0, 1_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05")),
    )
    orders = (
        _make_order(
            order_id="buy-gtc-root",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=10.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.0,
            metadata={"order_sequence": 1},
        ),
        _make_order(
            order_id="buy-gtc-leaf",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=9.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.5,
            replace_target_order_id="buy-gtc-root",
            metadata={"order_sequence": 2},
        ),
        _make_order(
            order_id="cancel-buy-gtc-leaf",
            trade_date="2024-01-05",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=0.0,
            order_type=OrderType.MARKET,
            tif=TimeInForce.DAY,
            cancel_target_order_id="buy-gtc-leaf",
            metadata={"order_sequence": 3},
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=200.0),
    )

    assert [(fill.order_id, fill.trade_date, fill.quantity) for fill in result.fills] == [
        ("buy-gtc-root", "2024-01-03", 3.0),
    ]
    assert [event.event_type for event in result.events] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    cancel_event = result.events[1]
    assert cancel_event.metadata["target_requested_quantity"] == pytest.approx(9.0)
    assert cancel_event.metadata["lineage_requested_quantity"] == pytest.approx(9.0)
    assert cancel_event.metadata["filled_quantity_total"] == pytest.approx(3.0)
    assert cancel_event.metadata["remaining_target_quantity"] == pytest.approx(6.0)
    assert cancel_event.metadata["lineage_filled_quantity_total"] == pytest.approx(3.0)
    assert cancel_event.metadata["lineage_remaining_quantity"] == pytest.approx(6.0)
    assert cancel_event.metadata["target_lineage_path"] == ("buy-gtc-root", "buy-gtc-leaf")

    assert [item.reason_code for item in result.rejections] == ["order_replaced", "order_cancelled"]
    cancel_rejection = result.rejections[1]
    assert cancel_rejection.order_id == "buy-gtc-leaf"
    assert cancel_rejection.metadata["filled_quantity_total"] == pytest.approx(3.0)
    assert cancel_rejection.metadata["remaining_order_quantity"] == pytest.approx(6.0)
    assert cancel_rejection.metadata["lineage_filled_quantity_total"] == pytest.approx(3.0)
    assert cancel_rejection.metadata["lineage_remaining_quantity"] == pytest.approx(6.0)


def test_long_only_next_open_execution_policy_modifies_replacement_leaf_with_root_priority() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                            pd.Timestamp("2024-01-05"),
                        ],
                        "open": [10.0, 10.0, 10.0, 10.0],
                        "ask_price": [10.0, 10.6, 10.6, 10.4],
                        "bid_price": [10.0, 9.8, 9.9, 10.1],
                        "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05")),
    )
    orders = (
        _make_order(
            order_id="buy-gtc-root",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=10.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.0,
            metadata={"order_sequence": 1},
        ),
        _make_order(
            order_id="buy-gtc-leaf",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=9.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.3,
            replace_target_order_id="buy-gtc-root",
            metadata={"order_sequence": 2},
        ),
        _make_order(
            order_id="modify-buy-gtc-leaf",
            trade_date="2024-01-04",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=6.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.5,
            modify_target_order_id="buy-gtc-leaf",
            metadata={"order_sequence": 3},
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=200.0),
    )

    assert [event.event_type for event in result.events] == [
        "replace_acknowledged",
        "modify_acknowledged",
    ]
    assert result.events[1].metadata["target_order_id"] == "buy-gtc-leaf"
    assert result.events[1].metadata["target_lineage_path"] == ("buy-gtc-root", "buy-gtc-leaf")
    assert result.events[1].metadata["priority_trade_date"] == "2024-01-03"
    assert result.events[1].metadata["priority_sequence"] == 2
    assert result.events[1].metadata["priority_origin_order_id"] == "buy-gtc-leaf"
    assert result.events[1].metadata["priority_origin_kind"] == "replacement_submission"
    assert result.events[1].metadata["target_priority_origin_order_id"] == "buy-gtc-leaf"
    assert result.events[1].metadata["target_priority_origin_kind"] == "replacement_submission"
    assert [item.reason_code for item in result.rejections] == ["order_replaced"]
    assert [(fill.order_id, fill.trade_date, fill.quantity) for fill in result.fills] == [
        ("buy-gtc-leaf", "2024-01-05", 6.0),
    ]
    assert result.fills[0].metadata["active_modify_action_order_id"] == "modify-buy-gtc-leaf"
    assert result.fills[0].metadata["modify_revision_index"] == 1
    assert result.fills[0].metadata["priority_trade_date"] == "2024-01-03"
    assert result.fills[0].metadata["priority_origin_order_id"] == "buy-gtc-leaf"
    assert result.fills[0].metadata["priority_origin_kind"] == "replacement_submission"
    assert result.fills[0].metadata["lineage_path"] == ("buy-gtc-root", "buy-gtc-leaf")
    assert result.fills[0].metadata["order_requested_quantity"] == pytest.approx(6.0)


def test_long_only_next_open_execution_policy_replacement_leaf_resets_queue_priority_against_older_resting_order() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-01"),
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0, 10.0],
                        "ask_price": [10.0, 10.6, 10.6, 10.0],
                        "bid_price": [10.0, 9.8, 9.8, 9.8],
                        "volume": [1_000.0, 1_000.0, 1_000.0, 6.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0, 6.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0, 6.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(
            order_id="buy-gtc-resting-old",
            trade_date="2024-01-01",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=4.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.5,
            metadata={"order_sequence": 1},
        ),
        _make_order(
            order_id="buy-gtc-root",
            trade_date="2024-01-01",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=4.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.0,
            metadata={"order_sequence": 2},
        ),
        _make_order(
            order_id="buy-gtc-leaf",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=4.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.5,
            replace_target_order_id="buy-gtc-root",
            metadata={"order_sequence": 1},
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=200.0),
    )

    assert [event.event_type for event in result.events] == ["replace_acknowledged"]
    assert sorted(item.reason_code for item in result.rejections) == ["gtc_expired", "order_replaced"]
    assert [(fill.order_id, fill.trade_date, fill.quantity) for fill in result.fills] == [
        ("buy-gtc-resting-old", "2024-01-04", 4.0),
        ("buy-gtc-leaf", "2024-01-04", 2.0),
    ]
    assert result.fills[1].metadata["priority_trade_date"] == "2024-01-02"
    assert result.fills[1].metadata["priority_sequence"] == 1
    assert result.fills[1].metadata["priority_origin_order_id"] == "buy-gtc-leaf"
    assert result.fills[1].metadata["priority_origin_kind"] == "replacement_submission"
    assert result.fills[1].metadata["bar_liquidity_before"] == pytest.approx(2.0)
    leaf_expired = next(item for item in result.rejections if item.order_id == "buy-gtc-leaf")
    assert leaf_expired.metadata["priority_trade_date"] == "2024-01-02"
    assert leaf_expired.metadata["priority_origin_kind"] == "replacement_submission"
    assert leaf_expired.metadata["last_attempt_reason_code"] == "partial_fill_volume_cap"


def test_long_only_next_open_execution_policy_ignores_modify_target_on_replaced_ancestor() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                            pd.Timestamp("2024-01-05"),
                        ],
                        "open": [10.0, 10.0, 10.0, 10.0],
                        "ask_price": [10.0, 10.6, 10.6, 10.4],
                        "bid_price": [10.0, 9.8, 9.9, 10.1],
                        "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05")),
    )
    orders = (
        _make_order(
            order_id="buy-gtc-root",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=10.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.0,
            metadata={"order_sequence": 1},
        ),
        _make_order(
            order_id="buy-gtc-leaf",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=9.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.5,
            replace_target_order_id="buy-gtc-root",
            metadata={"order_sequence": 2},
        ),
        _make_order(
            order_id="modify-stale-root",
            trade_date="2024-01-04",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=8.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.6,
            modify_target_order_id="buy-gtc-root",
            metadata={"order_sequence": 3},
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=200.0),
    )

    assert [event.event_type for event in result.events] == ["replace_acknowledged"]
    assert [item.reason_code for item in result.rejections] == ["order_replaced"]
    assert [(fill.order_id, fill.trade_date, fill.quantity) for fill in result.fills] == [
        ("buy-gtc-leaf", "2024-01-05", 9.0),
    ]
    assert result.fills[0].metadata.get("active_modify_action_order_id") is None


def test_long_only_next_open_execution_policy_ignores_cancel_target_on_replaced_ancestor() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                            pd.Timestamp("2024-01-05"),
                        ],
                        "open": [10.0, 10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0, 10.4],
                        "ask_price": [10.0, 10.6, 10.6, 10.4],
                        "bid_price": [10.0, 9.8, 9.9, 10.1],
                        "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05")),
    )
    orders = (
        _make_order(
            order_id="buy-gtc-root",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=10.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.0,
            metadata={"order_sequence": 1},
        ),
        _make_order(
            order_id="buy-gtc-leaf",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=9.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.5,
            replace_target_order_id="buy-gtc-root",
            metadata={"order_sequence": 2},
        ),
        _make_order(
            order_id="cancel-stale-root",
            trade_date="2024-01-04",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=0.0,
            order_type=OrderType.MARKET,
            tif=TimeInForce.DAY,
            cancel_target_order_id="buy-gtc-root",
            metadata={"order_sequence": 3},
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=200.0),
    )

    assert [event.event_type for event in result.events] == ["replace_acknowledged"]
    assert [item.reason_code for item in result.rejections] == ["order_replaced"]
    assert [(fill.order_id, fill.trade_date, fill.quantity) for fill in result.fills] == [
        ("buy-gtc-leaf", "2024-01-05", 9.0),
    ]


def test_long_only_next_open_execution_policy_ignores_competing_stale_replace_target() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                            pd.Timestamp("2024-01-05"),
                        ],
                        "open": [10.0, 10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0, 10.3],
                        "ask_price": [10.0, 10.6, 10.35, 10.25],
                        "bid_price": [10.0, 9.8, 9.9, 10.1],
                        "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05")),
    )
    orders = (
        _make_order(
            order_id="buy-gtc-root",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=10.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.0,
            metadata={"order_sequence": 1},
        ),
        _make_order(
            order_id="buy-gtc-mid",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=9.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.3,
            replace_target_order_id="buy-gtc-root",
            metadata={"order_sequence": 2},
        ),
        _make_order(
            order_id="buy-gtc-stale-competitor",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=8.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.4,
            replace_target_order_id="buy-gtc-root",
            metadata={"order_sequence": 3},
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=200.0),
    )

    assert [event.event_type for event in result.events] == ["replace_acknowledged"]
    assert [event.order_id for event in result.events] == ["buy-gtc-mid"]
    assert [item.reason_code for item in result.rejections] == ["order_replaced"]
    assert [(fill.order_id, fill.trade_date, fill.quantity) for fill in result.fills] == [
        ("buy-gtc-mid", "2024-01-05", 9.0),
    ]


def test_long_only_next_open_execution_policy_can_cancel_new_leaf_after_same_day_replace() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0],
                        "ask_price": [10.0, 10.6, 10.4],
                        "bid_price": [10.0, 9.8, 10.0],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(
            order_id="buy-gtc-root",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=10.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.0,
            metadata={"order_sequence": 1},
        ),
        _make_order(
            order_id="buy-gtc-leaf",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=9.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.5,
            replace_target_order_id="buy-gtc-root",
            metadata={"order_sequence": 2},
        ),
        _make_order(
            order_id="cancel-buy-gtc-leaf",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=0.0,
            order_type=OrderType.MARKET,
            tif=TimeInForce.DAY,
            cancel_target_order_id="buy-gtc-leaf",
            metadata={"order_sequence": 3},
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=200.0),
    )

    assert result.fills == ()
    assert [event.event_type for event in result.events] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [event.order_id for event in result.events] == [
        "buy-gtc-leaf",
        "cancel-buy-gtc-leaf",
    ]
    assert [item.reason_code for item in result.rejections] == [
        "order_replaced",
        "order_cancelled",
    ]
    assert result.rejections[1].order_id == "buy-gtc-leaf"


def test_long_only_next_open_execution_policy_rejects_missing_modify_target() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0],
                        "ask_price": [10.0, 10.6, 10.0],
                        "bid_price": [10.0, 9.8, 9.9],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(
            order_id="buy-gtc-root",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=10.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.0,
            metadata={"order_sequence": 1},
        ),
        _make_order(
            order_id="modify-missing-target",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=9.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.1,
            modify_target_order_id="missing-target",
            metadata={"order_sequence": 2},
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=200.0),
    )

    assert result.events == ()
    assert [(fill.order_id, fill.trade_date, fill.quantity) for fill in result.fills] == [
        ("buy-gtc-root", "2024-01-04", 10.0),
    ]
    assert [item.reason_code for item in result.rejections] == ["invalid_control_target"]
    rejection = result.rejections[0]
    assert rejection.order_id == "modify-missing-target"
    assert rejection.metadata["control_action_kind"] == "modify"
    assert rejection.metadata["target_order_id"] == "missing-target"
    assert rejection.metadata["target_lookup_status"] == "missing_target"


def test_long_only_next_open_execution_policy_rejects_incompatible_cancel_target() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0],
                        "ask_price": [10.0, 10.6, 10.0],
                        "bid_price": [10.0, 9.8, 9.9],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0],
                    }
                ),
                "BBB.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [20.0, 20.0, 20.0],
                        "close": [20.0, 20.0, 20.0],
                        "ask_price": [20.0, 20.2, 20.1],
                        "bid_price": [20.0, 19.8, 19.9],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(
            order_id="buy-gtc-root",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=10.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.0,
            metadata={"order_sequence": 1},
        ),
        _make_order(
            order_id="cancel-wrong-symbol",
            trade_date="2024-01-03",
            symbol="BBB.SZ",
            side=ExecutionSide.BUY,
            quantity=0.0,
            order_type=OrderType.MARKET,
            tif=TimeInForce.DAY,
            cancel_target_order_id="buy-gtc-root",
            metadata={"order_sequence": 2},
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=200.0),
    )

    assert result.events == ()
    assert [(fill.order_id, fill.trade_date, fill.quantity) for fill in result.fills] == [
        ("buy-gtc-root", "2024-01-04", 10.0),
    ]
    assert [item.reason_code for item in result.rejections] == ["incompatible_control_target"]
    rejection = result.rejections[0]
    assert rejection.order_id == "cancel-wrong-symbol"
    assert rejection.metadata["control_action_kind"] == "cancel"
    assert rejection.metadata["target_order_id"] == "buy-gtc-root"
    assert rejection.metadata["target_lookup_status"] == "incompatible_target"


def test_long_only_next_open_execution_policy_rejects_inactive_cancel_target_after_prior_cancel() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0],
                        "ask_price": [10.0, 10.6, 10.5],
                        "bid_price": [10.0, 9.8, 9.9],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(
            order_id="buy-gtc-root",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=10.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.0,
            metadata={"order_sequence": 1},
        ),
        _make_order(
            order_id="cancel-buy-gtc-1",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=0.0,
            order_type=OrderType.MARKET,
            tif=TimeInForce.DAY,
            cancel_target_order_id="buy-gtc-root",
            metadata={"order_sequence": 2},
        ),
        _make_order(
            order_id="cancel-buy-gtc-2",
            trade_date="2024-01-04",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=0.0,
            order_type=OrderType.MARKET,
            tif=TimeInForce.DAY,
            cancel_target_order_id="buy-gtc-root",
            metadata={"order_sequence": 3},
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=200.0),
    )

    assert result.fills == ()
    assert [event.event_type for event in result.events] == ["cancel_acknowledged"]
    assert [item.reason_code for item in result.rejections] == [
        "invalid_control_target",
        "order_cancelled",
    ]
    assert result.rejections[0].order_id == "cancel-buy-gtc-2"
    assert result.rejections[0].metadata["target_lookup_status"] == "inactive_target"
    assert result.rejections[1].order_id == "buy-gtc-root"


@pytest.mark.parametrize(
    ("policy", "initial_cash"),
    (
        (LongOnlyNextOpenExecutionPolicy(lot_size=1), 200.0),
        (LongShortNextOpenExecutionPolicy(lot_size=1), 200.0),
    ),
    ids=("long_only", "long_short"),
)
def test_pending_gtc_replace_request_rejects_incompatible_target_without_touching_target(policy, initial_cash: float) -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0],
                        "ask_price": [10.0, 10.6, 10.0],
                        "bid_price": [10.0, 9.8, 9.9],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0],
                    }
                ),
                "BBB.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [20.0, 20.0, 20.0],
                        "close": [20.0, 20.0, 20.0],
                        "ask_price": [20.0, 20.2, 20.1],
                        "bid_price": [20.0, 19.8, 19.9],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(
            order_id="buy-gtc-root",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=10.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.0,
            metadata={"order_sequence": 1},
        ),
        _make_order(
            order_id="replace-wrong-side",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.SELL,
            quantity=8.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.1,
            replace_target_order_id="buy-gtc-root",
            metadata={"order_sequence": 2},
        ),
    )

    result = policy.simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=initial_cash),
    )

    assert result.events == ()
    assert [(fill.order_id, fill.trade_date, fill.quantity) for fill in result.fills] == [
        ("buy-gtc-root", "2024-01-04", 10.0),
    ]
    assert [item.reason_code for item in result.rejections] == ["incompatible_control_target"]
    rejection = result.rejections[0]
    assert rejection.order_id == "replace-wrong-side"
    assert rejection.metadata["control_action_kind"] == "replace"
    assert rejection.metadata["target_order_id"] == "buy-gtc-root"
    assert rejection.metadata["target_lookup_status"] == "incompatible_target"


def test_long_only_next_open_execution_policy_cancels_pending_gtc_limit() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "ask_price": [10.0, 10.5, 9.5],
                        "bid_price": [10.0, 9.8, 9.3],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(
            order_id="buy-gtc-cancelled",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=10.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.0,
        ),
        _make_order(
            order_id="cancel-buy-gtc",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=0.0,
            order_type=OrderType.MARKET,
            tif=TimeInForce.DAY,
            cancel_target_order_id="buy-gtc-cancelled",
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=1_000.0),
    )

    assert result.fills == ()
    assert [event.event_type for event in result.events] == ["cancel_acknowledged"]
    assert result.events[0].order_id == "cancel-buy-gtc"
    assert result.events[0].metadata["target_order_id"] == "buy-gtc-cancelled"
    assert result.events[0].metadata["remaining_target_quantity"] == pytest.approx(10.0)
    assert [item.reason_code for item in result.rejections] == ["order_cancelled"]
    assert result.rejections[0].order_id == "buy-gtc-cancelled"
    assert result.rejections[0].metadata["control_action_order_id"] == "cancel-buy-gtc"
    assert result.rejections[0].metadata["remaining_order_quantity"] == pytest.approx(10.0)


def test_long_only_next_open_execution_policy_uses_pending_sell_proceeds_as_buying_power() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                            pd.Timestamp("2024-01-05"),
                        ],
                        "open": [10.0, 10.0, 20.0, 20.0],
                        "volume": [1000.0, 1000.0, 1000.0, 1000.0],
                    }
                ),
                "BBB.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                            pd.Timestamp("2024-01-05"),
                        ],
                        "open": [10.0, 10.0, 10.0, 10.0],
                        "volume": [1000.0, 1000.0, 1000.0, 1000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05")),
    )
    run_spec = RunSpec(
        start_date="2024-01-02",
        end_date="2024-01-05",
        universe=("AAA.SZ", "BBB.SZ"),
        benchmark=None,
        frequency=Frequency.DAILY,
        execution_timing=ExecutionTiming.NEXT_OPEN,
        initial_cash=100.0,
    )
    orders = (
        _make_order(order_id="buy-a", trade_date="2024-01-02", symbol="AAA.SZ", side=ExecutionSide.BUY, quantity=10.0),
        _make_order(
            order_id="sell-a",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.SELL,
            quantity=10.0,
            metadata={"order_sequence": 1},
        ),
        _make_order(
            order_id="buy-b",
            trade_date="2024-01-03",
            symbol="BBB.SZ",
            side=ExecutionSide.BUY,
            quantity=15.0,
            metadata={"order_sequence": 2},
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=run_spec,
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [("buy-a", 10.0), ("sell-a", 10.0), ("buy-b", 15.0)]
    assert result.rejections == ()
    assert result.fills[2].metadata["settled_cash_before"] == pytest.approx(0.0)
    assert result.fills[2].metadata["pending_proceeds_before"] == pytest.approx(200.0)
    assert result.fills[2].metadata["buying_power_before"] == pytest.approx(200.0)
    assert result.fills[2].metadata["pending_proceeds_after"] == pytest.approx(50.0)
    assert result.fills[2].metadata["buying_power_after"] == pytest.approx(50.0)


def test_long_only_next_open_execution_policy_reads_settlement_lag_from_run_spec() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                            pd.Timestamp("2024-01-05"),
                            pd.Timestamp("2024-01-06"),
                        ],
                        "open": [10.0, 10.0, 20.0, 20.0, 20.0],
                        "volume": [1000.0, 1000.0, 1000.0, 1000.0, 1000.0],
                    }
                ),
                "BBB.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                            pd.Timestamp("2024-01-05"),
                            pd.Timestamp("2024-01-06"),
                        ],
                        "open": [10.0, 10.0, 10.0, 10.0, 10.0],
                        "volume": [1000.0, 1000.0, 1000.0, 1000.0, 1000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-06")),
    )
    run_spec = RunSpec(
        start_date="2024-01-02",
        end_date="2024-01-06",
        universe=("AAA.SZ", "BBB.SZ"),
        benchmark=None,
        frequency=Frequency.DAILY,
        execution_timing=ExecutionTiming.NEXT_OPEN,
        initial_cash=100.0,
        sell_cash_settlement_lag=2,
    )
    orders = (
        _make_order(order_id="buy-a", trade_date="2024-01-02", symbol="AAA.SZ", side=ExecutionSide.BUY, quantity=10.0),
        _make_order(
            order_id="sell-a",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.SELL,
            quantity=10.0,
            metadata={"order_sequence": 1},
        ),
        _make_order(
            order_id="buy-b",
            trade_date="2024-01-04",
            symbol="BBB.SZ",
            side=ExecutionSide.BUY,
            quantity=15.0,
            metadata={"order_sequence": 1},
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=run_spec,
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [("buy-a", 10.0), ("sell-a", 10.0), ("buy-b", 15.0)]
    assert result.fills[2].metadata["settled_cash_before"] == pytest.approx(0.0)
    assert result.fills[2].metadata["pending_proceeds_before"] == pytest.approx(200.0)
    assert result.fills[2].metadata["buying_power_before"] == pytest.approx(200.0)


def test_long_only_next_open_execution_policy_partial_fills_later_order_after_earlier_buy_consumes_buying_power() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                        "open": [10.0, 10.0],
                        "volume": [1000.0, 1000.0],
                    }
                ),
                "BBB.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                        "open": [10.0, 10.0],
                        "volume": [1000.0, 1000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03")),
    )
    run_spec = RunSpec(
        start_date="2024-01-02",
        end_date="2024-01-03",
        universe=("AAA.SZ", "BBB.SZ"),
        benchmark=None,
        frequency=Frequency.DAILY,
        execution_timing=ExecutionTiming.NEXT_OPEN,
        initial_cash=100.0,
    )
    orders = (
        _make_order(order_id="buy-a", trade_date="2024-01-02", symbol="AAA.SZ", side=ExecutionSide.BUY, quantity=8.0),
        _make_order(order_id="buy-b", trade_date="2024-01-02", symbol="BBB.SZ", side=ExecutionSide.BUY, quantity=8.0),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=run_spec,
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [("buy-a", 8.0), ("buy-b", 2.0)]
    assert result.fills[1].metadata["buying_power_before"] == pytest.approx(20.0)
    assert result.fills[1].metadata["buying_power_after"] == pytest.approx(0.0)
    assert [item.reason_code for item in result.rejections] == ["partial_fill_cash_limit"]


def test_long_only_next_open_execution_policy_partial_fills_when_sell_exceeds_available_position() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "volume": [1000.0, 1000.0, 1000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    run_spec = RunSpec(
        start_date="2024-01-02",
        end_date="2024-01-04",
        universe=("AAA.SZ",),
        benchmark=None,
        frequency=Frequency.DAILY,
        execution_timing=ExecutionTiming.NEXT_OPEN,
        initial_cash=100.0,
    )
    orders = (
        _make_order(order_id="buy-a", trade_date="2024-01-02", symbol="AAA.SZ", side=ExecutionSide.BUY, quantity=10.0),
        _make_order(order_id="sell-a", trade_date="2024-01-03", symbol="AAA.SZ", side=ExecutionSide.SELL, quantity=15.0),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=run_spec,
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [("buy-a", 10.0), ("sell-a", 10.0)]
    assert result.fills[1].metadata["position_quantity_before"] == pytest.approx(10.0)
    assert result.fills[1].metadata["position_quantity_after"] == pytest.approx(0.0)
    assert [item.reason_code for item in result.rejections] == ["partial_fill_position_limit"]


def test_long_only_next_open_execution_policy_uses_margin_loan_buying_power() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                        "open": [10.0, 10.0],
                        "volume": [10_000.0, 10_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03")),
    )
    orders = (
        _make_order(order_id="buy-margin", trade_date="2024-01-02", symbol="AAA.SZ", side=ExecutionSide.BUY, quantity=15.0),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=100.0, max_margin_loan=50.0),
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [("buy-margin", 15.0)]
    assert result.rejections == ()
    assert result.fills[0].metadata["settled_cash_after"] == pytest.approx(0.0)
    assert result.fills[0].metadata["margin_loan_after"] == pytest.approx(50.0)
    assert result.fills[0].metadata["margin_headroom_after"] == pytest.approx(0.0)
    assert result.fills[0].metadata["buying_power_after"] == pytest.approx(0.0)


def test_long_only_next_open_execution_policy_accrues_margin_interest_before_later_orders() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "volume": [10_000.0, 10_000.0, 10_000.0],
                    }
                ),
                "BBB.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "volume": [10_000.0, 10_000.0, 10_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(order_id="buy-margin-a", trade_date="2024-01-02", symbol="AAA.SZ", side=ExecutionSide.BUY, quantity=15.0),
        _make_order(order_id="buy-margin-b", trade_date="2024-01-03", symbol="BBB.SZ", side=ExecutionSide.BUY, quantity=5.0),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(
            initial_cash=100.0,
            max_margin_loan=100.0,
            margin_interest_daily_rate=0.1,
        ),
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [("buy-margin-a", 15.0), ("buy-margin-b", 4.0)]
    assert result.fills[1].metadata["margin_loan_before"] == pytest.approx(55.0)
    assert result.fills[1].metadata["margin_headroom_before"] == pytest.approx(45.0)
    assert result.fills[1].metadata["buying_power_before"] == pytest.approx(45.0)
    assert [item.reason_code for item in result.rejections] == ["partial_fill_cash_limit"]


def test_long_only_next_open_execution_policy_uses_intraday_credit_within_same_execution_date() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "volume": [10_000.0, 10_000.0, 10_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(
            order_id="buy-intraday",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=15.0,
            metadata={"order_sequence": 1},
        ),
        _make_order(
            order_id="sell-intraday",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.SELL,
            quantity=15.0,
            metadata={"order_sequence": 2},
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(
            initial_cash=100.0,
            intraday_credit_limit=50.0,
        ),
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [("buy-intraday", 15.0), ("sell-intraday", 15.0)]
    assert result.rejections == ()
    assert result.fills[0].metadata["intraday_credit_used_after"] == pytest.approx(50.0)
    assert result.fills[0].metadata["margin_loan_after"] == pytest.approx(0.0)
    assert result.fills[1].metadata["intraday_credit_used_after"] == pytest.approx(50.0)


def test_long_only_next_open_execution_policy_applies_margin_buffer_before_margin_draw() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                        "open": [10.0, 10.0],
                        "volume": [10_000.0, 10_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03")),
    )
    orders = (
        _make_order(order_id="buy-buffer", trade_date="2024-01-02", symbol="AAA.SZ", side=ExecutionSide.BUY, quantity=20.0),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(
            initial_cash=100.0,
            max_margin_loan=100.0,
            margin_buffer_ratio=0.25,
        ),
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [("buy-buffer", 17.0)]
    assert result.fills[0].metadata["margin_headroom_before"] == pytest.approx(75.0)
    assert result.fills[0].metadata["margin_loan_after"] == pytest.approx(70.0)
    assert [item.reason_code for item in result.rejections] == ["partial_fill_cash_limit"]


def test_long_only_next_open_execution_policy_caps_buy_by_maintenance_margin() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                        "open": [10.0, 10.0],
                        "close": [10.0, 10.0],
                        "volume": [10_000.0, 10_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03")),
    )
    orders = (
        _make_order(order_id="buy-maint", trade_date="2024-01-02", symbol="AAA.SZ", side=ExecutionSide.BUY, quantity=30.0),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(
            initial_cash=100.0,
            max_margin_loan=200.0,
            long_maintenance_margin_ratio=0.5,
        ),
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [("buy-maint", 20.0)]
    assert [item.reason_code for item in result.rejections] == ["partial_fill_maintenance_margin"]
    assert result.fills[0].metadata["maintenance_margin_requirement_before"] == pytest.approx(0.0)
    assert result.fills[0].metadata["maintenance_margin_excess_before"] == pytest.approx(100.0)
    assert result.fills[0].metadata["maintenance_margin_requirement_after"] == pytest.approx(100.0)
    assert result.fills[0].metadata["maintenance_margin_excess_after"] == pytest.approx(0.0)
    assert result.fills[0].metadata["margin_loan_after"] == pytest.approx(100.0)


def test_long_only_next_open_execution_policy_applies_house_maintenance_buffer_to_buy_limit() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                        "open": [10.0, 10.0],
                        "close": [10.0, 10.0],
                        "volume": [10_000.0, 10_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03")),
    )
    orders = (
        _make_order(order_id="buy-house-buffer", trade_date="2024-01-02", symbol="AAA.SZ", side=ExecutionSide.BUY, quantity=30.0),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(
            initial_cash=100.0,
            max_margin_loan=200.0,
            long_maintenance_margin_ratio=0.5,
            house_maintenance_margin_buffer_ratio=0.25,
        ),
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [("buy-house-buffer", 16.0)]
    assert [item.reason_code for item in result.rejections] == ["partial_fill_maintenance_margin"]
    assert result.fills[0].metadata["house_maintenance_margin_buffer_ratio"] == pytest.approx(0.25)
    assert result.fills[0].metadata["maintenance_margin_requirement_after"] == pytest.approx(80.0)
    assert result.fills[0].metadata["maintenance_margin_excess_after"] == pytest.approx(20.0)
    assert result.fills[0].metadata["maintenance_margin_target_excess_after"] == pytest.approx(20.0)
    assert result.rejections[0].metadata["house_maintenance_margin_buffer_ratio"] == pytest.approx(0.25)
    assert result.rejections[0].metadata["maintenance_margin_target_excess"] == pytest.approx(0.0)


def test_long_only_next_open_execution_policy_forces_maintenance_liquidation_on_later_date() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 8.0],
                        "close": [10.0, 10.0, 8.0],
                        "volume": [10_000.0, 10_000.0, 10_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(order_id="buy-margin-call", trade_date="2024-01-02", symbol="AAA.SZ", side=ExecutionSide.BUY, quantity=20.0),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(
            initial_cash=100.0,
            max_margin_loan=200.0,
            long_maintenance_margin_ratio=0.5,
        ),
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [
        ("buy-margin-call", 20.0),
        ("forced-maintenance:2024-01-04:AAA.SZ:sell:1", 5.0),
    ]
    assert result.rejections == ()
    forced_fill = result.fills[1]
    assert forced_fill.side is ExecutionSide.SELL
    assert forced_fill.metadata["system_generated"] is True
    assert forced_fill.metadata["forced_liquidation"] is True
    assert forced_fill.metadata["liquidation_reason"] == "maintenance_margin_call"
    assert forced_fill.metadata["maintenance_margin_requirement_before"] == pytest.approx(80.0)
    assert forced_fill.metadata["maintenance_margin_excess_before"] == pytest.approx(-20.0)
    assert forced_fill.metadata["maintenance_margin_requirement_after"] == pytest.approx(60.0)
    assert forced_fill.metadata["maintenance_margin_excess_after"] == pytest.approx(0.0)
    assert forced_fill.metadata["position_quantity_after"] == pytest.approx(15.0)
    assert forced_fill.metadata["pending_proceeds_after"] == pytest.approx(40.0)


def test_long_only_next_open_execution_policy_distinguishes_house_buffer_closeout_trigger() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 7.5],
                        "close": [10.0, 10.0, 7.5],
                        "volume": [10_000.0, 10_000.0, 10_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(
            order_id="buy-house-buffer-closeout",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=20.0,
            metadata={"order_sequence": 1},
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(
            initial_cash=125.0,
            max_margin_loan=75.0,
            long_maintenance_margin_ratio=0.5,
            house_maintenance_margin_buffer_ratio=0.25,
        ),
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [
        ("buy-house-buffer-closeout", 20.0),
        ("forced-maintenance:2024-01-04:AAA.SZ:sell:1", 4.0),
    ]
    assert result.rejections == ()
    forced_fill = result.fills[1]
    assert forced_fill.metadata["closeout_reason"] == "maintenance_margin_call"
    assert forced_fill.metadata["closeout_trigger_kind"] == "house_maintenance_buffer"
    assert forced_fill.metadata["closeout_target_shortfall_before"] == pytest.approx(18.75)
    assert forced_fill.metadata["maintenance_margin_excess_before"] == pytest.approx(0.0)
    assert forced_fill.metadata["maintenance_margin_target_excess_before"] == pytest.approx(18.75)
    assert forced_fill.metadata["maintenance_margin_excess_after"] == pytest.approx(15.0)
    assert forced_fill.metadata["maintenance_margin_target_excess_after"] == pytest.approx(15.0)


def test_long_only_next_open_execution_policy_emits_rejection_when_forced_maintenance_closeout_is_untradable() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 8.0],
                        "close": [10.0, 10.0, 8.0],
                        "volume": [10_000.0, 10_000.0, 10_000.0],
                        "is_limit_down": [False, False, True],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(order_id="buy-margin-untradable", trade_date="2024-01-02", symbol="AAA.SZ", side=ExecutionSide.BUY, quantity=20.0),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(
            initial_cash=100.0,
            max_margin_loan=200.0,
            long_maintenance_margin_ratio=0.5,
        ),
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [("buy-margin-untradable", 20.0)]
    assert [item.reason_code for item in result.rejections] == ["forced_closeout_untradable"]
    rejection = result.rejections[0]
    assert rejection.metadata["system_generated"] is True
    assert rejection.metadata["forced_closeout"] is True
    assert rejection.metadata["closeout_reason"] == "maintenance_margin_call"
    assert rejection.metadata["blocking_reason_code"] == "limit_down"
    assert rejection.metadata["required_closeout_quantity"] == pytest.approx(5.0)
    assert rejection.metadata["remaining_closeout_quantity"] == pytest.approx(5.0)
    assert rejection.metadata["maintenance_margin_requirement_before"] == pytest.approx(80.0)
    assert rejection.metadata["maintenance_margin_excess_before"] == pytest.approx(-20.0)


def test_long_only_next_open_execution_policy_prioritizes_largest_maintenance_burden_closeout() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [5.0, 5.0, 4.0],
                        "close": [5.0, 5.0, 4.0],
                        "volume": [10_000.0, 10_000.0, 10_000.0],
                    }
                ),
                "ZZZ.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [20.0, 20.0, 18.0],
                        "close": [20.0, 20.0, 18.0],
                        "volume": [10_000.0, 10_000.0, 10_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(
            order_id="buy-small-burden",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=20.0,
            metadata={"order_sequence": 1},
        ),
        _make_order(
            order_id="buy-large-burden",
            trade_date="2024-01-02",
            symbol="ZZZ.SZ",
            side=ExecutionSide.BUY,
            quantity=20.0,
            metadata={"order_sequence": 2},
        ),
    )

    result = LongOnlyNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(
            initial_cash=100.0,
            max_margin_loan=400.0,
            long_maintenance_margin_ratio=0.2,
        ),
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [
        ("buy-small-burden", 20.0),
        ("buy-large-burden", 20.0),
        ("forced-maintenance:2024-01-04:ZZZ.SZ:sell:1", 14.0),
    ]
    assert result.rejections == ()
    forced_fill = result.fills[2]
    assert forced_fill.metadata["closeout_candidate_rank"] == 1
    assert forced_fill.metadata["closeout_candidate_count"] == 2
    assert forced_fill.metadata["closeout_maintenance_burden_before"] == pytest.approx(72.0)
    assert forced_fill.metadata["position_quantity_before"] == pytest.approx(20.0)
    assert forced_fill.metadata["unfilled_quantity"] == pytest.approx(0.0)
    assert forced_fill.metadata["maintenance_margin_requirement_after"] == pytest.approx(37.6)
    assert forced_fill.metadata["maintenance_margin_excess_after"] == pytest.approx(2.4)


def test_long_short_next_open_execution_policy_blocks_short_proceeds_from_buying_power() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 8.0],
                        "close": [10.0, 10.0, 8.0],
                        "volume": [10_000.0, 10_000.0, 10_000.0],
                    }
                ),
                "BBB.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0],
                        "volume": [10_000.0, 10_000.0, 10_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(
            order_id="short-open",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.SHORT_SELL,
            quantity=10.0,
            metadata={"order_sequence": 1},
        ),
        _make_order(
            order_id="buy-blocked",
            trade_date="2024-01-03",
            symbol="BBB.SZ",
            side=ExecutionSide.BUY,
            quantity=15.0,
            metadata={"order_sequence": 1},
        ),
        _make_order(
            order_id="cover-short",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY_TO_COVER,
            quantity=10.0,
            metadata={"order_sequence": 2},
        ),
    )

    result = LongShortNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=100.0),
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [
        ("short-open", 10.0),
        ("buy-blocked", 10.0),
        ("cover-short", 10.0),
    ]
    assert [item.reason_code for item in result.rejections] == ["partial_fill_cash_limit"]
    assert result.fills[0].metadata["held_short_proceeds_after"] == pytest.approx(100.0)
    assert result.fills[1].metadata["held_short_proceeds_before"] == pytest.approx(100.0)
    assert result.fills[1].metadata["buying_power_before"] == pytest.approx(100.0)
    assert result.fills[1].metadata["covering_power_before"] == pytest.approx(200.0)
    assert result.fills[1].metadata["buying_power_after"] == pytest.approx(0.0)
    assert result.fills[2].metadata["covering_power_before"] == pytest.approx(100.0)
    assert result.fills[2].metadata["held_short_proceeds_after"] == pytest.approx(0.0)
    assert result.fills[2].metadata["cash_after"] == pytest.approx(20.0)


def test_long_short_next_open_execution_policy_caps_short_by_maintenance_margin() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                        "open": [10.0, 10.0],
                        "close": [10.0, 10.0],
                        "volume": [10_000.0, 10_000.0],
                        "short_borrow_available": [100.0, 100.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03")),
    )
    orders = (
        _make_order(order_id="short-maint", trade_date="2024-01-02", symbol="AAA.SZ", side=ExecutionSide.SHORT_SELL, quantity=30.0),
    )

    result = LongShortNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(
            initial_cash=100.0,
            short_maintenance_margin_ratio=0.5,
        ),
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [("short-maint", 20.0)]
    assert [item.reason_code for item in result.rejections] == ["partial_fill_maintenance_margin"]
    assert result.fills[0].metadata["maintenance_margin_requirement_before"] == pytest.approx(0.0)
    assert result.fills[0].metadata["maintenance_margin_excess_before"] == pytest.approx(100.0)
    assert result.fills[0].metadata["maintenance_margin_requirement_after"] == pytest.approx(100.0)
    assert result.fills[0].metadata["maintenance_margin_excess_after"] == pytest.approx(0.0)
    assert result.fills[0].metadata["held_short_proceeds_after"] == pytest.approx(200.0)


def test_long_short_next_open_execution_policy_applies_house_maintenance_buffer_to_short_limit() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                        "open": [10.0, 10.0],
                        "close": [10.0, 10.0],
                        "volume": [10_000.0, 10_000.0],
                        "short_borrow_available": [100.0, 100.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03")),
    )
    orders = (
        _make_order(
            order_id="short-house-buffer",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.SHORT_SELL,
            quantity=30.0,
        ),
    )

    result = LongShortNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(
            initial_cash=100.0,
            short_maintenance_margin_ratio=0.5,
            house_maintenance_margin_buffer_ratio=0.25,
        ),
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [("short-house-buffer", 16.0)]
    assert [item.reason_code for item in result.rejections] == ["partial_fill_maintenance_margin"]
    assert result.fills[0].metadata["house_maintenance_margin_buffer_ratio"] == pytest.approx(0.25)
    assert result.fills[0].metadata["maintenance_margin_requirement_after"] == pytest.approx(80.0)
    assert result.fills[0].metadata["maintenance_margin_excess_after"] == pytest.approx(20.0)
    assert result.fills[0].metadata["maintenance_margin_target_excess_after"] == pytest.approx(20.0)
    assert result.rejections[0].metadata["house_maintenance_margin_buffer_ratio"] == pytest.approx(0.25)
    assert result.rejections[0].metadata["maintenance_margin_target_excess"] == pytest.approx(0.0)


def test_long_short_next_open_execution_policy_forces_buy_to_cover_on_margin_call() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 12.0],
                        "close": [10.0, 10.0, 12.0],
                        "volume": [10_000.0, 10_000.0, 10_000.0],
                        "short_borrow_available": [100.0, 100.0, 100.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(
            order_id="short-margin-call",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.SHORT_SELL,
            quantity=20.0,
        ),
    )

    result = LongShortNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(
            initial_cash=100.0,
            short_maintenance_margin_ratio=0.5,
        ),
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [
        ("short-margin-call", 20.0),
        ("forced-maintenance:2024-01-04:AAA.SZ:buy_to_cover:1", 10.0),
    ]
    assert result.rejections == ()
    forced_fill = result.fills[1]
    assert forced_fill.side is ExecutionSide.BUY_TO_COVER
    assert forced_fill.metadata["system_generated"] is True
    assert forced_fill.metadata["forced_liquidation"] is True
    assert forced_fill.metadata["liquidation_reason"] == "maintenance_margin_call"
    assert forced_fill.metadata["maintenance_margin_requirement_before"] == pytest.approx(120.0)
    assert forced_fill.metadata["maintenance_margin_excess_before"] == pytest.approx(-60.0)
    assert forced_fill.metadata["maintenance_margin_requirement_after"] == pytest.approx(60.0)
    assert forced_fill.metadata["maintenance_margin_excess_after"] == pytest.approx(0.0)
    assert forced_fill.metadata["short_position_quantity_after"] == pytest.approx(10.0)
    assert forced_fill.metadata["held_short_proceeds_after"] == pytest.approx(100.0)
    assert forced_fill.metadata["available_cash_after"] == pytest.approx(80.0)


def test_long_short_next_open_execution_policy_emits_short_maintenance_closeout_insufficient_cash() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 100.0],
                        "close": [10.0, 10.0, 100.0],
                        "volume": [10_000.0, 10_000.0, 10_000.0],
                        "short_borrow_available": [100.0, 100.0, 100.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(
            order_id="short-maint-insufficient-cash",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.SHORT_SELL,
            quantity=1.0,
        ),
    )

    result = LongShortNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(
            initial_cash=10.0,
            short_maintenance_margin_ratio=0.9,
        ),
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [("short-maint-insufficient-cash", 1.0)]
    assert [item.reason_code for item in result.rejections] == ["forced_closeout_insufficient_cash"]
    rejection = result.rejections[0]
    assert rejection.metadata["closeout_reason"] == "maintenance_margin_call"
    assert rejection.metadata["required_closeout_quantity"] == pytest.approx(1.0)
    assert rejection.metadata["remaining_closeout_quantity"] == pytest.approx(1.0)
    assert rejection.metadata["covering_power_before"] == pytest.approx(20.0)


def test_long_short_next_open_execution_policy_emits_short_maintenance_closeout_unresolved() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 11.0],
                        "close": [10.0, 10.0, 11.0],
                        "volume": [10_000.0, 10_000.0, 10_000.0],
                        "short_borrow_available": [1_000.0, 1_000.0, 1_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(
            order_id="short-maint-unresolved",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.SHORT_SELL,
            quantity=200.0,
        ),
    )

    result = LongShortNextOpenExecutionPolicy(lot_size=100).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(
            initial_cash=1050.0,
            short_maintenance_margin_ratio=0.5,
        ),
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [("short-maint-unresolved", 200.0)]
    assert [item.reason_code for item in result.rejections] == ["forced_closeout_unresolved"]
    rejection = result.rejections[0]
    assert rejection.metadata["closeout_reason"] == "maintenance_margin_call"
    assert rejection.metadata["required_closeout_quantity"] == pytest.approx(45.4545454544)
    assert rejection.metadata["remaining_closeout_quantity"] == pytest.approx(45.4545454544)
    assert rejection.metadata["short_position_quantity_before"] == pytest.approx(200.0)


def test_long_short_next_open_execution_policy_tracks_depth_and_house_buffer_during_forced_closeout() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 20.0],
                        "close": [10.0, 10.0, 20.0],
                        "ask_price_1": [10.0, 10.0, 20.0],
                        "ask_volume_1": [1_000.0, 1_000.0, 100.0],
                        "ask_price_2": [10.0, 10.0, 25.0],
                        "ask_volume_2": [1_000.0, 1_000.0, 100.0],
                        "bid_price_1": [10.0, 10.0, 19.5],
                        "bid_volume_1": [1_000.0, 1_000.0, 1_000.0],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
                        "short_borrow_available": [1_000.0, 1_000.0, 1_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(
            order_id="short-maint-depth",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.SHORT_SELL,
            quantity=200.0,
        ),
    )

    result = LongShortNextOpenExecutionPolicy(lot_size=100).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(
            initial_cash=1_600.0,
            short_maintenance_margin_ratio=0.5,
            house_maintenance_margin_buffer_ratio=0.25,
        ),
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [
        ("short-maint-depth", 200.0),
        ("forced-maintenance:2024-01-04:AAA.SZ:buy_to_cover:1", 100.0),
    ]
    assert [item.reason_code for item in result.rejections] == ["forced_closeout_insufficient_cash"]
    forced_fill = result.fills[1]
    assert forced_fill.metadata["liquidity_pool"] == "ask_depth"
    assert forced_fill.metadata["house_maintenance_margin_buffer_ratio"] == pytest.approx(0.25)
    assert forced_fill.metadata["closeout_executable_quantity_before"] == pytest.approx(100.0)
    assert forced_fill.metadata["closeout_cash_gap_before"] == pytest.approx(100.0)
    assert forced_fill.metadata["closeout_status_after"] == "partial"
    assert len(forced_fill.metadata["depth_levels_consumed"]) == 1
    assert forced_fill.metadata["depth_levels_consumed"][0]["price_source"] == "ask_price_1"


def test_long_short_next_open_execution_policy_mixes_short_cover_and_long_liquidation_during_margin_call() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 30.0],
                        "close": [10.0, 10.0, 30.0],
                        "ask_price": [10.0, 10.0, 30.0],
                        "bid_price": [10.0, 10.0, 29.5],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
                        "short_borrow_available": [1_000.0, 1_000.0, 1_000.0],
                    }
                ),
                "BBB.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0],
                        "ask_price": [10.0, 10.0, 10.5],
                        "bid_price": [10.0, 10.0, 10.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
                        "short_borrow_available": [1_000.0, 1_000.0, 1_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(
            order_id="mixed-long",
            trade_date="2024-01-02",
            symbol="BBB.SZ",
            side=ExecutionSide.BUY,
            quantity=1.0,
            metadata={"order_sequence": 1},
        ),
        _make_order(
            order_id="mixed-short",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.SHORT_SELL,
            quantity=5.0,
            metadata={"order_sequence": 2},
        ),
    )

    result = LongShortNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(
            initial_cash=100.0,
            long_maintenance_margin_ratio=0.5,
            short_maintenance_margin_ratio=0.5,
            house_maintenance_margin_buffer_ratio=0.25,
        ),
    )

    assert [(fill.order_id, fill.symbol, fill.side, fill.quantity) for fill in result.fills] == [
        ("mixed-long", "BBB.SZ", ExecutionSide.BUY, 1.0),
        ("mixed-short", "AAA.SZ", ExecutionSide.SHORT_SELL, 5.0),
        ("forced-maintenance:2024-01-04:AAA.SZ:buy_to_cover:1", "AAA.SZ", ExecutionSide.BUY_TO_COVER, 4.0),
        ("forced-maintenance:2024-01-04:BBB.SZ:sell:2", "BBB.SZ", ExecutionSide.SELL, 1.0),
        ("forced-maintenance:2024-01-04:AAA.SZ:buy_to_cover:3", "AAA.SZ", ExecutionSide.BUY_TO_COVER, 1.0),
    ]
    assert result.rejections == ()
    first_cover = result.fills[2]
    long_closeout = result.fills[3]
    final_cover = result.fills[4]
    assert first_cover.metadata["closeout_candidate_rank"] == 1
    assert first_cover.metadata["closeout_candidate_count"] == 2
    assert first_cover.metadata["closeout_trigger_kind"] == "maintenance_margin_call"
    assert first_cover.metadata["closeout_target_shortfall_before"] == pytest.approx(100.0)
    assert first_cover.metadata["closeout_executable_quantity_before"] == pytest.approx(4.0)
    assert first_cover.metadata["closeout_cash_gap_before"] == pytest.approx(1.0)
    assert first_cover.metadata["closeout_status_after"] == "partial"
    assert long_closeout.metadata["closeout_candidate_rank"] == 2
    assert long_closeout.metadata["closeout_candidate_count"] == 2
    assert long_closeout.metadata["pending_proceeds_after"] == pytest.approx(10.0)
    assert long_closeout.metadata["closeout_target_shortfall_before"] == pytest.approx(25.0)
    assert long_closeout.metadata["closeout_status_after"] == "partial"
    assert final_cover.metadata["closeout_candidate_rank"] == 1
    assert final_cover.metadata["closeout_candidate_count"] == 1
    assert final_cover.metadata["closeout_target_shortfall_before"] == pytest.approx(18.75)
    assert final_cover.metadata["closeout_status_after"] == "resolved"


def test_long_short_next_open_execution_policy_shares_borrow_capacity_across_same_bar_queue() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                        "open": [10.0, 10.0],
                        "close": [10.0, 10.0],
                        "volume": [10_000.0, 10_000.0],
                        "short_borrow_available": [100.0, 6.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03")),
    )
    orders = (
        _make_order(
            order_id="short-b1",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.SHORT_SELL,
            quantity=4.0,
            metadata={"order_sequence": 1},
        ),
        _make_order(
            order_id="short-b2",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.SHORT_SELL,
            quantity=4.0,
            metadata={"order_sequence": 2},
        ),
    )

    result = LongShortNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=100.0),
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [("short-b1", 4.0), ("short-b2", 2.0)]
    assert [item.reason_code for item in result.rejections] == ["partial_fill_borrow_limit"]
    assert result.fills[0].metadata["borrow_capacity_before"] == pytest.approx(6.0)
    assert result.fills[0].metadata["borrow_capacity_after"] == pytest.approx(2.0)
    assert result.fills[1].metadata["borrow_capacity_before"] == pytest.approx(2.0)
    assert result.fills[1].metadata["borrow_capacity_after"] == pytest.approx(0.0)


def test_long_short_next_open_execution_policy_allocates_borrow_pricing_tiers_across_existing_short() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                        "open": [10.0, 10.0],
                        "close": [10.0, 10.0],
                        "volume": [10_000.0, 10_000.0],
                        "short_borrow_available": [100.0, 100.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03")),
    )
    orders = (
        _make_order(
            order_id="short-tier-1",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.SHORT_SELL,
            quantity=3.0,
            metadata={"order_sequence": 1},
        ),
        _make_order(
            order_id="short-tier-2",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.SHORT_SELL,
            quantity=4.0,
            metadata={"order_sequence": 2},
        ),
    )

    result = LongShortNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(
            initial_cash=100.0,
            short_borrow_rate_tiers=(
                ShortBorrowRateTier(up_to_quantity=5.0, daily_rate=0.01),
                ShortBorrowRateTier(up_to_quantity=10.0, daily_rate=0.02),
            ),
        ),
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [("short-tier-1", 3.0), ("short-tier-2", 4.0)]
    assert result.rejections == ()
    assert result.fills[0].metadata["borrow_rate_tier_allocations"] == (
        {
            "quantity": 3.0,
            "daily_rate": 0.01,
            "tier_index": 1,
            "up_to_quantity": 5.0,
            "rate_source": "tier",
        },
    )
    assert result.fills[1].metadata["borrow_rate_tier_allocations"] == (
        {
            "quantity": 2.0,
            "daily_rate": 0.01,
            "tier_index": 1,
            "up_to_quantity": 5.0,
            "rate_source": "tier",
        },
        {
            "quantity": 2.0,
            "daily_rate": 0.02,
            "tier_index": 2,
            "up_to_quantity": 10.0,
            "rate_source": "tier",
        },
    )
    assert result.fills[1].metadata["short_borrow_daily_rate_effective"] == pytest.approx(0.015)


def test_long_short_next_open_execution_policy_caps_later_short_by_locate_headroom() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0],
                        "volume": [10_000.0, 10_000.0, 10_000.0],
                        "short_borrow_available": [100.0, 100.0, 100.0],
                        "short_locate_available": [100.0, 10.0, 6.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(order_id="short-locate-1", trade_date="2024-01-02", symbol="AAA.SZ", side=ExecutionSide.SHORT_SELL, quantity=4.0),
        _make_order(order_id="short-locate-2", trade_date="2024-01-03", symbol="AAA.SZ", side=ExecutionSide.SHORT_SELL, quantity=4.0),
    )

    result = LongShortNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=100.0),
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [("short-locate-1", 4.0), ("short-locate-2", 2.0)]
    assert [item.reason_code for item in result.rejections] == ["partial_fill_locate_limit"]
    assert result.fills[0].metadata["locate_capacity_before"] == pytest.approx(10.0)
    assert result.fills[0].metadata["locate_capacity_after"] == pytest.approx(6.0)
    assert result.fills[1].metadata["locate_capacity_before"] == pytest.approx(2.0)
    assert result.fills[1].metadata["locate_capacity_after"] == pytest.approx(0.0)


def test_long_short_next_open_execution_policy_cover_releases_locate_headroom() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0],
                        "volume": [10_000.0, 10_000.0, 10_000.0],
                        "short_borrow_available": [100.0, 100.0, 100.0],
                        "short_locate_available": [100.0, 10.0, 6.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(order_id="short-open", trade_date="2024-01-02", symbol="AAA.SZ", side=ExecutionSide.SHORT_SELL, quantity=4.0),
        _make_order(
            order_id="cover-locate",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY_TO_COVER,
            quantity=2.0,
            metadata={"order_sequence": 1},
        ),
        _make_order(
            order_id="short-reuse-locate",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.SHORT_SELL,
            quantity=4.0,
            metadata={"order_sequence": 2},
        ),
    )

    result = LongShortNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=100.0),
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [
        ("short-open", 4.0),
        ("cover-locate", 2.0),
        ("short-reuse-locate", 4.0),
    ]
    assert result.rejections == ()
    assert result.fills[2].metadata["locate_capacity_before"] == pytest.approx(4.0)
    assert result.fills[2].metadata["locate_capacity_after"] == pytest.approx(0.0)
    assert result.fills[2].metadata["short_position_quantity_after"] == pytest.approx(6.0)


def test_long_short_next_open_execution_policy_forces_locate_recall_closeout_on_later_date() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0],
                        "volume": [10_000.0, 10_000.0, 10_000.0],
                        "short_borrow_available": [100.0, 100.0, 100.0],
                        "short_locate_available": [100.0, 100.0, 5.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(order_id="short-locate-recall", trade_date="2024-01-02", symbol="AAA.SZ", side=ExecutionSide.SHORT_SELL, quantity=8.0),
    )

    result = LongShortNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=100.0),
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [
        ("short-locate-recall", 8.0),
        ("locate-recall:2024-01-04:AAA.SZ:buy_to_cover:1", 3.0),
    ]
    assert result.rejections == ()
    forced_fill = result.fills[1]
    assert forced_fill.side is ExecutionSide.BUY_TO_COVER
    assert forced_fill.metadata["system_generated"] is True
    assert forced_fill.metadata["locate_recall"] is True
    assert forced_fill.metadata["closeout_reason"] == "locate_recall"
    assert forced_fill.metadata["locate_limit_before"] == pytest.approx(5.0)
    assert forced_fill.metadata["locate_required_reduction_before"] == pytest.approx(3.0)
    assert forced_fill.metadata["locate_required_reduction_after"] == pytest.approx(0.0)
    assert forced_fill.metadata["short_position_quantity_after"] == pytest.approx(5.0)


def test_long_short_next_open_execution_policy_emits_rejection_for_partial_locate_recall_closeout() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0],
                        "volume": [10_000.0, 10_000.0, 2.0],
                        "short_borrow_available": [100.0, 100.0, 100.0],
                        "short_locate_available": [100.0, 100.0, 4.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(order_id="short-locate-partial", trade_date="2024-01-02", symbol="AAA.SZ", side=ExecutionSide.SHORT_SELL, quantity=8.0),
    )

    result = LongShortNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=100.0),
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [
        ("short-locate-partial", 8.0),
        ("locate-recall:2024-01-04:AAA.SZ:buy_to_cover:1", 2.0),
    ]
    assert [item.reason_code for item in result.rejections] == ["forced_closeout_insufficient_liquidity"]
    forced_fill = result.fills[1]
    assert forced_fill.metadata["forced_closeout"] is True
    assert forced_fill.metadata["closeout_status_after"] == "partial"
    assert forced_fill.metadata["closeout_remaining_quantity_after"] == pytest.approx(2.0)
    assert forced_fill.metadata["short_position_quantity_after"] == pytest.approx(6.0)
    rejection = result.rejections[0]
    assert rejection.metadata["system_generated"] is True
    assert rejection.metadata["forced_closeout"] is True
    assert rejection.metadata["closeout_reason"] == "locate_recall"
    assert rejection.metadata["required_closeout_quantity"] == pytest.approx(2.0)
    assert rejection.metadata["remaining_closeout_quantity"] == pytest.approx(2.0)
    assert rejection.metadata["bar_liquidity_before"] == pytest.approx(0.0)
    assert rejection.metadata["covering_power_before"] == pytest.approx(160.0)


def test_long_short_next_open_execution_policy_emits_rejection_for_locate_recall_when_covering_power_is_insufficient() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 100.0],
                        "close": [10.0, 10.0, 100.0],
                        "volume": [10_000.0, 10_000.0, 10_000.0],
                        "short_borrow_available": [100.0, 100.0, 100.0],
                        "short_locate_available": [100.0, 100.0, 4.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(
            order_id="short-locate-no-cash",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.SHORT_SELL,
            quantity=8.0,
        ),
    )

    result = LongShortNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=1.0),
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [("short-locate-no-cash", 8.0)]
    assert [item.reason_code for item in result.rejections] == ["forced_closeout_insufficient_cash"]
    rejection = result.rejections[0]
    assert rejection.metadata["system_generated"] is True
    assert rejection.metadata["forced_closeout"] is True
    assert rejection.metadata["closeout_reason"] == "locate_recall"
    assert rejection.metadata["required_closeout_quantity"] == pytest.approx(4.0)
    assert rejection.metadata["remaining_closeout_quantity"] == pytest.approx(4.0)
    assert rejection.metadata["covering_power_before"] == pytest.approx(81.0)
    assert rejection.metadata["available_cash_before"] == pytest.approx(1.0)


def test_long_short_next_open_execution_policy_emits_rejection_for_locate_recall_when_closeout_cannot_fill_min_lot() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0],
                        "volume": [10_000.0, 10_000.0, 10_000.0],
                        "short_borrow_available": [1000.0, 1000.0, 1000.0],
                        "short_locate_available": [1000.0, 1000.0, 150.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(
            order_id="short-locate-min-lot",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.SHORT_SELL,
            quantity=200.0,
        ),
    )

    result = LongShortNextOpenExecutionPolicy(lot_size=100).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=100.0),
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [("short-locate-min-lot", 200.0)]
    assert [item.reason_code for item in result.rejections] == ["forced_closeout_unresolved"]
    rejection = result.rejections[0]
    assert rejection.metadata["system_generated"] is True
    assert rejection.metadata["forced_closeout"] is True
    assert rejection.metadata["closeout_reason"] == "locate_recall"
    assert rejection.metadata["required_closeout_quantity"] == pytest.approx(50.0)
    assert rejection.metadata["remaining_closeout_quantity"] == pytest.approx(50.0)
    assert rejection.metadata["covering_power_before"] == pytest.approx(2100.0)


def test_long_short_next_open_execution_policy_uses_side_specific_orderbook_pools() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-01"),
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0, 10.0],
                        "volume": [1000.0, 1000.0, 3.0, 3.0],
                        "ask_volume": [1000.0, 1000.0, 3.0, 3.0],
                        "bid_volume": [1000.0, 1000.0, 3.0, 3.0],
                        "short_borrow_available": [1000.0, 1000.0, 1000.0, 1000.0],
                        "short_locate_available": [1000.0, 1000.0, 1000.0, 1000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04")),
    )
    orders = (
        _make_order(
            order_id="short-open-side-book",
            trade_date="2024-01-01",
            symbol="AAA.SZ",
            side=ExecutionSide.SHORT_SELL,
            quantity=5.0,
        ),
        _make_order(
            order_id="cover-side-book",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY_TO_COVER,
            quantity=3.0,
            metadata={"order_sequence": 1},
        ),
        _make_order(
            order_id="reshort-side-book",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.SHORT_SELL,
            quantity=3.0,
            metadata={"order_sequence": 2},
        ),
    )

    result = LongShortNextOpenExecutionPolicy(lot_size=1).simulate(
        orders=orders,
        market_data=market_data,
        run_spec=_make_run_spec(initial_cash=100.0),
    )

    assert [(fill.order_id, fill.quantity) for fill in result.fills] == [
        ("short-open-side-book", 5.0),
        ("cover-side-book", 3.0),
        ("reshort-side-book", 3.0),
    ]
    assert result.rejections == ()
    assert result.fills[1].metadata["liquidity_pool"] == "ask_volume"
    assert result.fills[2].metadata["liquidity_pool"] == "bid_volume"
    assert result.fills[1].metadata["bar_liquidity_before"] == pytest.approx(3.0)
    assert result.fills[2].metadata["bar_liquidity_before"] == pytest.approx(3.0)
