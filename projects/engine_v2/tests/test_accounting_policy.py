from __future__ import annotations

import pandas as pd
import pytest

from engine_v2.accounting import LongOnlyAccountingPolicy, LongShortAccountingPolicy
from engine_v2.api.models import RunSpec, ShortBorrowRateTier
from engine_v2.data import MarketDataBundle, PricePanel, TradingCalendar
from engine_v2.domain import ExecutionSide, ExecutionTiming, Fill, Frequency, OrderRejection
from engine_v2.domain.orders import Order
from engine_v2.domain.enums import OrderType, TimeInForce


pytestmark = pytest.mark.unit


def _make_run_spec() -> RunSpec:
    return RunSpec(
        start_date="2024-01-02",
        end_date="2024-01-04",
        universe=("AAA.SZ", "BBB.SZ"),
        benchmark=None,
        frequency=Frequency.DAILY,
        execution_timing=ExecutionTiming.NEXT_OPEN,
        initial_cash=10_000.0,
    )


def _make_market_data() -> MarketDataBundle:
    return MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03"), pd.Timestamp("2024-01-04")],
                        "close": [10.0, 10.0, 12.0],
                    }
                ),
                "BBB.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03"), pd.Timestamp("2024-01-04")],
                        "close": [20.0, 21.0, 22.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )


def _make_extended_run_spec(
    *,
    initial_cash: float = 10_000.0,
    end_date: str = "2024-01-05",
    sell_cash_settlement_lag: int = 1,
    max_margin_loan: float = 0.0,
    margin_interest_daily_rate: float = 0.0,
    intraday_credit_limit: float = 0.0,
    margin_buffer_ratio: float = 0.0,
    long_maintenance_margin_ratio: float = 0.0,
    short_maintenance_margin_ratio: float = 0.0,
    short_borrow_daily_rate: float = 0.0,
    short_borrow_rate_tiers: tuple[ShortBorrowRateTier, ...] = (),
) -> RunSpec:
    return RunSpec(
        start_date="2024-01-02",
        end_date=end_date,
        universe=("AAA.SZ", "BBB.SZ"),
        benchmark=None,
        frequency=Frequency.DAILY,
        execution_timing=ExecutionTiming.NEXT_OPEN,
        initial_cash=initial_cash,
        sell_cash_settlement_lag=sell_cash_settlement_lag,
        max_margin_loan=max_margin_loan,
        margin_interest_daily_rate=margin_interest_daily_rate,
        intraday_credit_limit=intraday_credit_limit,
        margin_buffer_ratio=margin_buffer_ratio,
        long_maintenance_margin_ratio=long_maintenance_margin_ratio,
        short_maintenance_margin_ratio=short_maintenance_margin_ratio,
        short_borrow_daily_rate=short_borrow_daily_rate,
        short_borrow_rate_tiers=short_borrow_rate_tiers,
    )


def _make_extended_market_data() -> MarketDataBundle:
    return MarketDataBundle(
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
                        "close": [10.0, 12.0, 12.0, 13.0, 13.5],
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
                        "close": [20.0, 21.0, 22.0, 23.0, 24.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-06")),
    )


def _make_order(
    *,
    order_id: str,
    trade_date: str,
    symbol: str,
    quantity: float,
    side: ExecutionSide = ExecutionSide.BUY,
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


def test_long_only_accounting_policy_builds_daily_ledger_and_realized_pnl() -> None:
    orders = (
        _make_order(
            order_id="buy-aaa",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            quantity=100.0,
            metadata={"reserved_cash": 1_001.0},
        ),
    )
    fills = (
        Fill(
            fill_id="buy-aaa",
            order_id="buy-aaa",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=100.0,
            price=10.0,
            gross_amount=1000.0,
            fees=1.0,
            taxes=0.0,
        ),
        Fill(
            fill_id="sell-aaa",
            order_id="sell-aaa",
            trade_date="2024-01-04",
            symbol="AAA.SZ",
            side=ExecutionSide.SELL,
            quantity=100.0,
            price=12.0,
            gross_amount=1200.0,
            fees=1.2,
            taxes=0.6,
        ),
    )

    ledger, positions_end = LongOnlyAccountingPolicy().build_ledger(
        orders=orders,
        fills=fills,
        market_data=_make_market_data(),
        run_spec=_make_run_spec(),
    )

    assert [snapshot.trade_date for snapshot in ledger] == ["2024-01-02", "2024-01-03", "2024-01-04"]
    assert ledger[0].cash == pytest.approx(10_000.0)
    assert ledger[0].blocked_cash == pytest.approx(1_001.0)
    assert ledger[0].available_cash == pytest.approx(8_999.0)
    assert ledger[1].cash == pytest.approx(8_999.0)
    assert ledger[1].blocked_cash == pytest.approx(0.0)
    assert ledger[1].available_cash == pytest.approx(8_999.0)
    assert ledger[1].market_value_long == pytest.approx(1_000.0)
    assert ledger[1].unrealized_pnl == pytest.approx(-1.0)
    assert ledger[1].equity == pytest.approx(9_999.0)
    assert ledger[2].cash == pytest.approx(8_999.0)
    assert ledger[2].pending_proceeds == pytest.approx(1_198.2)
    assert ledger[2].buying_power == pytest.approx(10_197.2)
    assert ledger[2].realized_pnl == pytest.approx(197.2)
    assert ledger[2].market_value_long == pytest.approx(0.0)
    assert ledger[2].equity == pytest.approx(10_197.2)
    assert positions_end == ()


def test_long_only_accounting_policy_keeps_remaining_fifo_positions() -> None:
    fills = (
        Fill(
            fill_id="buy-a1",
            order_id="buy-a1",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=100.0,
            price=10.0,
            gross_amount=1000.0,
            fees=0.0,
            taxes=0.0,
        ),
        Fill(
            fill_id="buy-a2",
            order_id="buy-a2",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=100.0,
            price=11.0,
            gross_amount=1100.0,
            fees=0.0,
            taxes=0.0,
        ),
        Fill(
            fill_id="sell-a",
            order_id="sell-a",
            trade_date="2024-01-04",
            symbol="AAA.SZ",
            side=ExecutionSide.SELL,
            quantity=150.0,
            price=12.0,
            gross_amount=1800.0,
            fees=0.0,
            taxes=0.0,
        ),
    )

    ledger, positions_end = LongOnlyAccountingPolicy().build_ledger(
        fills=fills,
        market_data=_make_market_data(),
        run_spec=_make_run_spec(),
    )

    assert len(positions_end) == 1
    assert positions_end[0].symbol == "AAA.SZ"
    assert positions_end[0].open_date == "2024-01-03"
    assert positions_end[0].quantity == pytest.approx(50.0)
    assert positions_end[0].cost_basis == pytest.approx(11.0)
    assert ledger[-1].cash == pytest.approx(7_900.0)
    assert ledger[-1].pending_proceeds == pytest.approx(1_800.0)
    assert ledger[-1].buying_power == pytest.approx(9_700.0)
    assert ledger[-1].realized_pnl == pytest.approx(250.0)
    assert ledger[-1].unrealized_pnl == pytest.approx(50.0)
    assert ledger[-1].market_value_long == pytest.approx(600.0)
    assert ledger[-1].equity == pytest.approx(10_300.0)


def test_long_only_accounting_policy_persists_grid_add_metadata_on_new_lot() -> None:
    fills = (
        Fill(
            fill_id="grid-add-fill",
            order_id="grid-add",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=100.0,
            price=10.0,
            gross_amount=1000.0,
            fees=0.0,
            taxes=0.0,
            metadata={
                "grid_action": "add",
                "grid_add_count_before": 0,
                "grid_add_count_after": 1,
            },
        ),
    )

    _, positions_end = LongOnlyAccountingPolicy().build_ledger(
        fills=fills,
        market_data=_make_market_data(),
        run_spec=_make_run_spec(),
    )

    assert len(positions_end) == 1
    assert positions_end[0].metadata["grid_action"] == "add"
    assert positions_end[0].metadata["grid_add_count"] == 1


def test_long_only_accounting_policy_tracks_pending_proceeds_and_next_day_settlement() -> None:
    fills = (
        Fill(
            fill_id="buy-a",
            order_id="buy-a",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=100.0,
            price=10.0,
            gross_amount=1000.0,
            fees=0.0,
            taxes=0.0,
        ),
        Fill(
            fill_id="sell-a",
            order_id="sell-a",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.SELL,
            quantity=100.0,
            price=12.0,
            gross_amount=1200.0,
            fees=0.0,
            taxes=0.0,
        ),
    )

    ledger, positions_end = LongOnlyAccountingPolicy().build_ledger(
        fills=fills,
        market_data=_make_extended_market_data(),
        run_spec=_make_extended_run_spec(),
    )

    assert [snapshot.trade_date for snapshot in ledger] == ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]
    assert ledger[1].cash == pytest.approx(9_000.0)
    assert ledger[1].pending_proceeds == pytest.approx(1_200.0)
    assert ledger[1].available_cash == pytest.approx(9_000.0)
    assert ledger[1].buying_power == pytest.approx(10_200.0)
    assert ledger[1].equity == pytest.approx(10_200.0)
    assert ledger[2].cash == pytest.approx(10_200.0)
    assert ledger[2].pending_proceeds == pytest.approx(0.0)
    assert ledger[2].buying_power == pytest.approx(10_200.0)
    assert positions_end == ()


def test_long_only_accounting_policy_extends_ledger_for_post_window_fill_and_settlement() -> None:
    fills = (
        Fill(
            fill_id="buy-a",
            order_id="buy-a",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=100.0,
            price=10.0,
            gross_amount=1000.0,
            fees=0.0,
            taxes=0.0,
        ),
        Fill(
            fill_id="sell-a",
            order_id="sell-a",
            trade_date="2024-01-05",
            symbol="AAA.SZ",
            side=ExecutionSide.SELL,
            quantity=100.0,
            price=12.0,
            gross_amount=1200.0,
            fees=0.0,
            taxes=0.0,
        ),
    )

    ledger, positions_end = LongOnlyAccountingPolicy().build_ledger(
        fills=fills,
        market_data=_make_extended_market_data(),
        run_spec=_make_extended_run_spec(end_date="2024-01-04", sell_cash_settlement_lag=1),
    )

    assert [snapshot.trade_date for snapshot in ledger] == [
        "2024-01-02",
        "2024-01-03",
        "2024-01-04",
        "2024-01-05",
        "2024-01-06",
    ]
    assert ledger[3].pending_proceeds == pytest.approx(1_200.0)
    assert ledger[4].cash == pytest.approx(10_200.0)
    assert ledger[4].pending_proceeds == pytest.approx(0.0)
    assert positions_end == ()


def test_long_only_accounting_policy_uses_run_spec_settlement_lag_configuration() -> None:
    fills = (
        Fill(
            fill_id="buy-a",
            order_id="buy-a",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=100.0,
            price=10.0,
            gross_amount=1000.0,
            fees=0.0,
            taxes=0.0,
        ),
        Fill(
            fill_id="sell-a",
            order_id="sell-a",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.SELL,
            quantity=100.0,
            price=12.0,
            gross_amount=1200.0,
            fees=0.0,
            taxes=0.0,
        ),
    )

    ledger, _ = LongOnlyAccountingPolicy().build_ledger(
        fills=fills,
        market_data=_make_extended_market_data(),
        run_spec=_make_extended_run_spec(end_date="2024-01-06", sell_cash_settlement_lag=2),
    )

    assert [snapshot.trade_date for snapshot in ledger] == [
        "2024-01-02",
        "2024-01-03",
        "2024-01-04",
        "2024-01-05",
        "2024-01-06",
    ]
    assert ledger[1].pending_proceeds == pytest.approx(1_200.0)
    assert ledger[2].pending_proceeds == pytest.approx(1_200.0)
    assert ledger[2].cash == pytest.approx(9_000.0)
    assert ledger[3].pending_proceeds == pytest.approx(0.0)
    assert ledger[3].cash == pytest.approx(10_200.0)


def test_long_only_accounting_policy_releases_blocked_cash_after_execution_rejection() -> None:
    orders = (
        _make_order(
            order_id="buy-reject",
            trade_date="2024-01-02",
            symbol="BBB.SZ",
            quantity=25.0,
            metadata={"reserved_cash": 500.0},
        ),
    )
    rejections = (
        OrderRejection(
            rejection_id="buy-reject:rejected:no_volume",
            order_id="buy-reject",
            stage="execution",
            trade_date="2024-01-02",
            symbol="BBB.SZ",
            side=ExecutionSide.BUY,
            requested_quantity=25.0,
            reason_code="no_volume",
            metadata={"next_bar_trade_date": "2024-01-03"},
        ),
    )

    ledger, positions_end = LongOnlyAccountingPolicy().build_ledger(
        orders=orders,
        fills=(),
        rejections=rejections,
        market_data=_make_market_data(),
        run_spec=_make_run_spec(),
    )

    assert ledger[0].blocked_cash == pytest.approx(500.0)
    assert ledger[0].available_cash == pytest.approx(9_500.0)
    assert ledger[1].cash == pytest.approx(10_000.0)
    assert ledger[1].blocked_cash == pytest.approx(0.0)
    assert ledger[1].available_cash == pytest.approx(10_000.0)
    assert positions_end == ()


def test_long_only_accounting_policy_aggregates_multiple_same_day_reservations() -> None:
    orders = (
        _make_order(
            order_id="buy-a",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            quantity=100.0,
            metadata={"reserved_cash": 1_200.0},
        ),
        _make_order(
            order_id="buy-b",
            trade_date="2024-01-02",
            symbol="BBB.SZ",
            quantity=90.0,
            metadata={"reserved_cash": 1_800.0},
        ),
    )
    rejections = (
        OrderRejection(
            rejection_id="buy-a:rejected:limit_up",
            order_id="buy-a",
            stage="execution",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            requested_quantity=100.0,
            reason_code="limit_up",
            metadata={"next_bar_trade_date": "2024-01-03"},
        ),
        OrderRejection(
            rejection_id="buy-b:rejected:no_volume",
            order_id="buy-b",
            stage="execution",
            trade_date="2024-01-02",
            symbol="BBB.SZ",
            side=ExecutionSide.BUY,
            requested_quantity=90.0,
            reason_code="no_volume",
            metadata={"next_bar_trade_date": "2024-01-03"},
        ),
    )

    ledger, _ = LongOnlyAccountingPolicy().build_ledger(
        orders=orders,
        fills=(),
        rejections=rejections,
        market_data=_make_market_data(),
        run_spec=_make_run_spec(),
    )

    assert ledger[0].blocked_cash == pytest.approx(3_000.0)
    assert ledger[0].available_cash == pytest.approx(7_000.0)
    assert ledger[1].blocked_cash == pytest.approx(0.0)
    assert ledger[1].available_cash == pytest.approx(10_000.0)


def test_long_only_accounting_policy_tracks_margin_loan_and_financing_cost() -> None:
    fills = (
        Fill(
            fill_id="buy-margin",
            order_id="buy-margin",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=15.0,
            price=10.0,
            gross_amount=150.0,
            fees=0.0,
            taxes=0.0,
        ),
    )
    run_spec = RunSpec(
        start_date="2024-01-02",
        end_date="2024-01-05",
        universe=("AAA.SZ",),
        benchmark=None,
        frequency=Frequency.DAILY,
        execution_timing=ExecutionTiming.NEXT_OPEN,
        initial_cash=100.0,
        max_margin_loan=50.0,
        margin_interest_daily_rate=0.1,
    )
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
                        "close": [10.0, 10.0, 10.0, 10.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05")),
    )

    ledger, positions_end = LongOnlyAccountingPolicy().build_ledger(
        fills=fills,
        market_data=market_data,
        run_spec=run_spec,
    )

    assert ledger[1].cash == pytest.approx(0.0)
    assert ledger[1].margin_loan == pytest.approx(55.0)
    assert ledger[1].margin_headroom == pytest.approx(0.0)
    assert ledger[1].buying_power == pytest.approx(0.0)
    assert ledger[1].realized_pnl == pytest.approx(-5.0)
    assert ledger[1].equity == pytest.approx(95.0)
    assert ledger[2].margin_loan == pytest.approx(60.5)
    assert ledger[2].realized_pnl == pytest.approx(-10.5)
    assert len(positions_end) == 1
    assert positions_end[0].quantity == pytest.approx(15.0)


def test_long_only_accounting_policy_settled_sell_proceeds_repay_margin_loan_before_cash() -> None:
    fills = (
        Fill(
            fill_id="buy-margin",
            order_id="buy-margin",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=15.0,
            price=10.0,
            gross_amount=150.0,
            fees=0.0,
            taxes=0.0,
        ),
        Fill(
            fill_id="sell-margin",
            order_id="sell-margin",
            trade_date="2024-01-04",
            symbol="AAA.SZ",
            side=ExecutionSide.SELL,
            quantity=15.0,
            price=10.0,
            gross_amount=150.0,
            fees=0.0,
            taxes=0.0,
        ),
    )
    run_spec = RunSpec(
        start_date="2024-01-02",
        end_date="2024-01-05",
        universe=("AAA.SZ",),
        benchmark=None,
        frequency=Frequency.DAILY,
        execution_timing=ExecutionTiming.NEXT_OPEN,
        initial_cash=100.0,
        sell_cash_settlement_lag=1,
        max_margin_loan=50.0,
    )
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
                        "close": [10.0, 10.0, 10.0, 10.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05")),
    )

    ledger, positions_end = LongOnlyAccountingPolicy().build_ledger(
        fills=fills,
        market_data=market_data,
        run_spec=run_spec,
    )

    assert ledger[1].margin_loan == pytest.approx(50.0)
    assert ledger[2].cash == pytest.approx(0.0)
    assert ledger[2].pending_proceeds == pytest.approx(150.0)
    assert ledger[2].margin_loan == pytest.approx(50.0)
    assert ledger[2].equity == pytest.approx(100.0)
    assert ledger[3].cash == pytest.approx(100.0)
    assert ledger[3].pending_proceeds == pytest.approx(0.0)
    assert ledger[3].margin_loan == pytest.approx(0.0)
    assert positions_end == ()


def test_long_only_accounting_policy_net_intraday_credit_with_same_day_pending_proceeds() -> None:
    fills = (
        Fill(
            fill_id="buy-intraday",
            order_id="buy-intraday",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=15.0,
            price=10.0,
            gross_amount=150.0,
            fees=0.0,
            taxes=0.0,
        ),
        Fill(
            fill_id="sell-intraday",
            order_id="sell-intraday",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.SELL,
            quantity=15.0,
            price=10.0,
            gross_amount=150.0,
            fees=0.0,
            taxes=0.0,
        ),
    )

    run_spec = RunSpec(
        start_date="2024-01-02",
        end_date="2024-01-05",
        universe=("AAA.SZ",),
        benchmark=None,
        frequency=Frequency.DAILY,
        execution_timing=ExecutionTiming.NEXT_OPEN,
        initial_cash=100.0,
        intraday_credit_limit=50.0,
    )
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
                        "close": [10.0, 10.0, 10.0, 10.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05")),
    )

    ledger, positions_end = LongOnlyAccountingPolicy().build_ledger(
        fills=fills,
        market_data=market_data,
        run_spec=run_spec,
    )

    assert ledger[1].pending_proceeds == pytest.approx(100.0)
    assert ledger[1].intraday_credit_used == pytest.approx(0.0)
    assert ledger[1].intraday_credit_headroom == pytest.approx(50.0)
    assert ledger[1].margin_loan == pytest.approx(0.0)
    assert ledger[1].available_cash == pytest.approx(0.0)
    assert ledger[1].buying_power == pytest.approx(150.0)
    assert ledger[1].equity == pytest.approx(100.0)
    assert ledger[2].available_cash == pytest.approx(100.0)
    assert ledger[2].pending_proceeds == pytest.approx(0.0)
    assert positions_end == ()


def test_long_only_accounting_policy_applies_margin_buffer_to_overnight_headroom() -> None:
    fills = (
        Fill(
            fill_id="buy-buffer",
            order_id="buy-buffer",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=17.0,
            price=10.0,
            gross_amount=170.0,
            fees=0.0,
            taxes=0.0,
        ),
    )
    run_spec = RunSpec(
        start_date="2024-01-02",
        end_date="2024-01-05",
        universe=("AAA.SZ",),
        benchmark=None,
        frequency=Frequency.DAILY,
        execution_timing=ExecutionTiming.NEXT_OPEN,
        initial_cash=100.0,
        max_margin_loan=100.0,
        margin_buffer_ratio=0.25,
    )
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
                        "close": [10.0, 10.0, 10.0, 10.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05")),
    )

    ledger, _ = LongOnlyAccountingPolicy().build_ledger(
        fills=fills,
        market_data=market_data,
        run_spec=run_spec,
    )

    assert ledger[1].margin_loan == pytest.approx(70.0)
    assert ledger[1].margin_headroom == pytest.approx(5.0)
    assert ledger[1].buying_power == pytest.approx(5.0)


def test_long_only_accounting_policy_tracks_maintenance_margin_requirement_and_excess() -> None:
    fills = (
        Fill(
            fill_id="buy-maint",
            order_id="buy-maint",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=20.0,
            price=10.0,
            gross_amount=200.0,
            fees=0.0,
            taxes=0.0,
        ),
    )
    run_spec = RunSpec(
        start_date="2024-01-02",
        end_date="2024-01-05",
        universe=("AAA.SZ",),
        benchmark=None,
        frequency=Frequency.DAILY,
        execution_timing=ExecutionTiming.NEXT_OPEN,
        initial_cash=100.0,
        max_margin_loan=200.0,
        long_maintenance_margin_ratio=0.5,
    )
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
                        "close": [10.0, 10.0, 10.0, 10.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05")),
    )

    ledger, _ = LongOnlyAccountingPolicy().build_ledger(
        fills=fills,
        market_data=market_data,
        run_spec=run_spec,
    )

    assert ledger[1].maintenance_margin_requirement == pytest.approx(100.0)
    assert ledger[1].maintenance_margin_excess == pytest.approx(0.0)
    assert ledger[1].margin_loan == pytest.approx(100.0)
    assert ledger[1].equity == pytest.approx(100.0)


def test_long_short_accounting_policy_tracks_short_collateral_and_borrow_cost() -> None:
    fills = (
        Fill(
            fill_id="short-a",
            order_id="short-a",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.SHORT_SELL,
            quantity=10.0,
            price=10.0,
            gross_amount=100.0,
            fees=0.0,
            taxes=0.0,
        ),
        Fill(
            fill_id="cover-a",
            order_id="cover-a",
            trade_date="2024-01-04",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY_TO_COVER,
            quantity=10.0,
            price=9.0,
            gross_amount=90.0,
            fees=0.0,
            taxes=0.0,
        ),
    )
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
                        "close": [10.0, 8.0, 9.0],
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
        short_borrow_daily_rate=0.01,
    )

    ledger, positions_end = LongShortAccountingPolicy().build_ledger(
        fills=fills,
        market_data=market_data,
        run_spec=run_spec,
    )

    assert [snapshot.trade_date for snapshot in ledger] == ["2024-01-02", "2024-01-03", "2024-01-04"]
    assert ledger[0].cash == pytest.approx(199.0)
    assert ledger[0].blocked_cash == pytest.approx(100.0)
    assert ledger[0].available_cash == pytest.approx(99.0)
    assert ledger[0].market_value_short == pytest.approx(100.0)
    assert ledger[0].realized_pnl == pytest.approx(-1.0)
    assert ledger[0].equity == pytest.approx(99.0)
    assert ledger[1].cash == pytest.approx(198.2)
    assert ledger[1].blocked_cash == pytest.approx(100.0)
    assert ledger[1].available_cash == pytest.approx(98.2)
    assert ledger[1].market_value_short == pytest.approx(80.0)
    assert ledger[1].unrealized_pnl == pytest.approx(20.0)
    assert ledger[1].realized_pnl == pytest.approx(-1.8)
    assert ledger[1].equity == pytest.approx(118.2)
    assert ledger[2].cash == pytest.approx(108.2)
    assert ledger[2].blocked_cash == pytest.approx(0.0)
    assert ledger[2].market_value_short == pytest.approx(0.0)
    assert ledger[2].realized_pnl == pytest.approx(8.2)
    assert ledger[2].equity == pytest.approx(108.2)
    assert positions_end == ()


def test_long_short_accounting_policy_applies_borrow_pricing_tiers_per_short_lot() -> None:
    fills = (
        Fill(
            fill_id="short-tier-1",
            order_id="short-tier-1",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.SHORT_SELL,
            quantity=3.0,
            price=10.0,
            gross_amount=30.0,
            fees=0.0,
            taxes=0.0,
        ),
        Fill(
            fill_id="short-tier-2",
            order_id="short-tier-2",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.SHORT_SELL,
            quantity=4.0,
            price=10.0,
            gross_amount=40.0,
            fees=0.0,
            taxes=0.0,
        ),
    )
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
                        "close": [10.0, 10.0, 10.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )

    ledger, positions_end = LongShortAccountingPolicy().build_ledger(
        fills=fills,
        market_data=market_data,
        run_spec=_make_extended_run_spec(
            initial_cash=100.0,
            end_date="2024-01-04",
            short_borrow_rate_tiers=(
                ShortBorrowRateTier(up_to_quantity=5.0, daily_rate=0.01),
                ShortBorrowRateTier(up_to_quantity=10.0, daily_rate=0.02),
            ),
        ),
    )

    assert [lot.quantity for lot in positions_end] == pytest.approx([3.0, 2.0, 2.0])
    assert [lot.borrow_daily_rate for lot in positions_end] == pytest.approx([0.01, 0.01, 0.02])
    assert [lot.borrow_cost for lot in positions_end] == pytest.approx([0.9, 0.4, 0.8])
    assert ledger[-1].realized_pnl == pytest.approx(-2.1)
    assert ledger[-1].available_cash == pytest.approx(97.9)
    assert ledger[-1].equity == pytest.approx(97.9)


def test_long_short_accounting_policy_tracks_short_maintenance_margin_requirement_and_excess() -> None:
    fills = (
        Fill(
            fill_id="short-maint",
            order_id="short-maint",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.SHORT_SELL,
            quantity=20.0,
            price=10.0,
            gross_amount=200.0,
            fees=0.0,
            taxes=0.0,
        ),
    )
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
                        "close": [10.0, 10.0, 10.0],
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
        short_maintenance_margin_ratio=0.5,
    )

    ledger, positions_end = LongShortAccountingPolicy().build_ledger(
        fills=fills,
        market_data=market_data,
        run_spec=run_spec,
    )

    assert ledger[0].maintenance_margin_requirement == pytest.approx(100.0)
    assert ledger[0].maintenance_margin_excess == pytest.approx(0.0)
    assert ledger[0].blocked_cash == pytest.approx(200.0)
    assert ledger[0].equity == pytest.approx(100.0)
    assert len(positions_end) == 1
