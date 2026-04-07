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
    metadata: dict[str, object] | None = None,
) -> Order:
    return Order(
        order_id=order_id,
        trade_date=trade_date,
        symbol=symbol,
        side=side,
        quantity=quantity,
        order_type=OrderType.MARKET,
        tif=TimeInForce.DAY,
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
