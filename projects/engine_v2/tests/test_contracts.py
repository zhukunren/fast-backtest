from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit

from engine_v2.api.errors import InvalidEngineRequestError
from engine_v2 import EngineRequest, RunResult, RunSpec, ShortBorrowRateTier, run_backtest_v2
from engine_v2.accounting import AccountingPolicy
from engine_v2.analytics import AnalyticsPolicy
from engine_v2.data import MarketDataBundle, PricePanel, TradingCalendar
from engine_v2.domain import ExecutionSide, ExecutionTiming, Frequency, IntentSide, Order, OrderType, SignalIntent, TimeInForce
from engine_v2.execution import ExecutionPolicy
from engine_v2.portfolio import PortfolioContext, PortfolioPolicy


class DummyStrategy:
    def generate_intents(self, *, run_spec: RunSpec, market_data: MarketDataBundle):
        return (
            SignalIntent(
                trade_date=run_spec.start_date,
                symbol="000001.SZ",
                side=IntentSide.LONG,
                score=1.0,
            ),
        )


class DummyPortfolioPolicy:
    def build_orders(self, *, intents, context: PortfolioContext):
        return ()


class DummyExecutionPolicy:
    def simulate(self, *, orders, market_data: MarketDataBundle, run_spec: RunSpec):
        return ()


class DummyAccountingPolicy:
    def build_ledger(self, *, orders=(), fills=(), rejections=(), market_data: MarketDataBundle, run_spec: RunSpec):
        del orders, rejections
        return (), ()


class DummyAnalyticsPolicy:
    def build_diagnostics(self, *, result: RunResult):
        return {"status": "ok", "run_id": result.run_id}


def _make_request() -> EngineRequest:
    return EngineRequest(
        run_spec=RunSpec(
            start_date="2024-01-01",
            end_date="2024-12-31",
            universe=("000001.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=1_000_000.0,
        ),
        strategy=DummyStrategy(),
        market_data=MarketDataBundle(
            prices=PricePanel(),
            calendar=TradingCalendar(("2024-01-02",)),
        ),
        portfolio_policy=DummyPortfolioPolicy(),
        execution_policy=DummyExecutionPolicy(),
        accounting_policy=DummyAccountingPolicy(),
        analytics_policy=DummyAnalyticsPolicy(),
    )


def test_engine_v2_public_api_exports_contract_surface() -> None:
    assert EngineRequest.__module__ == "engine_v2.api.models"
    assert RunSpec.__module__ == "engine_v2.api.models"
    assert ShortBorrowRateTier.__module__ == "engine_v2.api.models"
    assert callable(run_backtest_v2)
    assert PortfolioPolicy.__module__ == "engine_v2.portfolio.protocols"
    assert ExecutionPolicy.__module__ == "engine_v2.execution.protocols"
    assert AccountingPolicy.__module__ == "engine_v2.accounting.protocols"
    assert AnalyticsPolicy.__module__ == "engine_v2.analytics.protocols"


def test_run_result_empty_factory_keeps_contract_constructible() -> None:
    request = _make_request()
    result = RunResult.empty(request, diagnostics={"source": "unit_test"})

    assert result.run_id == "engine_v2_draft"
    assert result.request is request
    assert result.orders == ()
    assert result.fills == ()
    assert result.events == ()
    assert result.ledger == ()
    assert result.positions_end == ()
    assert result.rejections == ()
    assert result.diagnostics["status"] == "empty"
    assert result.diagnostics["source"] == "unit_test"
    assert result.has_activity() is False


def test_run_backtest_v2_returns_constructed_result() -> None:
    request = _make_request()
    result = run_backtest_v2(request)

    assert result.request is request
    assert result.run_id.startswith("engine_v2:")
    assert result.orders == ()
    assert result.fills == ()
    assert result.events == ()
    assert result.ledger == ()
    assert result.positions_end == ()
    assert result.rejections == ()
    assert result.diagnostics["status"] == "ok"


def test_run_spec_rejects_negative_sell_cash_settlement_lag() -> None:
    with pytest.raises(InvalidEngineRequestError, match="sell_cash_settlement_lag"):
        RunSpec(
            start_date="2024-01-01",
            end_date="2024-12-31",
            universe=("000001.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=1_000_000.0,
            sell_cash_settlement_lag=-1,
        )


def test_run_spec_rejects_negative_margin_configuration() -> None:
    with pytest.raises(InvalidEngineRequestError, match="max_margin_loan"):
        RunSpec(
            start_date="2024-01-01",
            end_date="2024-12-31",
            universe=("000001.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=1_000_000.0,
            max_margin_loan=-1.0,
        )

    with pytest.raises(InvalidEngineRequestError, match="margin_interest_daily_rate"):
        RunSpec(
            start_date="2024-01-01",
            end_date="2024-12-31",
            universe=("000001.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=1_000_000.0,
            margin_interest_daily_rate=-0.01,
        )

    with pytest.raises(InvalidEngineRequestError, match="intraday_credit_limit"):
        RunSpec(
            start_date="2024-01-01",
            end_date="2024-12-31",
            universe=("000001.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=1_000_000.0,
            intraday_credit_limit=-1.0,
        )

    with pytest.raises(InvalidEngineRequestError, match="margin_buffer_ratio"):
        RunSpec(
            start_date="2024-01-01",
            end_date="2024-12-31",
            universe=("000001.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=1_000_000.0,
            margin_buffer_ratio=1.5,
        )

    with pytest.raises(InvalidEngineRequestError, match="long_maintenance_margin_ratio"):
        RunSpec(
            start_date="2024-01-01",
            end_date="2024-12-31",
            universe=("000001.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=1_000_000.0,
            long_maintenance_margin_ratio=-0.1,
        )

    with pytest.raises(InvalidEngineRequestError, match="short_maintenance_margin_ratio"):
        RunSpec(
            start_date="2024-01-01",
            end_date="2024-12-31",
            universe=("000001.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=1_000_000.0,
            short_maintenance_margin_ratio=-0.1,
        )

    with pytest.raises(InvalidEngineRequestError, match="house_maintenance_margin_buffer_ratio"):
        RunSpec(
            start_date="2024-01-01",
            end_date="2024-12-31",
            universe=("000001.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=1_000_000.0,
            house_maintenance_margin_buffer_ratio=-0.1,
        )


def test_run_spec_rejects_negative_short_borrow_rate() -> None:
    with pytest.raises(InvalidEngineRequestError, match="short_borrow_daily_rate"):
        RunSpec(
            start_date="2024-01-01",
            end_date="2024-12-31",
            universe=("000001.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=1_000_000.0,
            short_borrow_daily_rate=-0.01,
        )


def test_short_borrow_rate_tier_validates_public_contract() -> None:
    with pytest.raises(InvalidEngineRequestError, match="up_to_quantity"):
        ShortBorrowRateTier(up_to_quantity=0.0, daily_rate=0.01)

    with pytest.raises(InvalidEngineRequestError, match="daily_rate"):
        ShortBorrowRateTier(up_to_quantity=100.0, daily_rate=-0.01)


def test_run_spec_rejects_non_increasing_short_borrow_rate_tiers() -> None:
    with pytest.raises(InvalidEngineRequestError, match="short_borrow_rate_tiers"):
        RunSpec(
            start_date="2024-01-01",
            end_date="2024-12-31",
            universe=("000001.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=1_000_000.0,
            short_borrow_rate_tiers=(
                ShortBorrowRateTier(up_to_quantity=10.0, daily_rate=0.02),
                ShortBorrowRateTier(up_to_quantity=10.0, daily_rate=0.03),
            ),
        )


def test_order_requires_limit_price_for_limit_orders() -> None:
    with pytest.raises(ValueError, match="limit_price"):
        Order(
            order_id="limit-missing",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=10.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.DAY,
            reason="unit_test",
        )


def test_order_rejects_gtc_market_orders() -> None:
    with pytest.raises(ValueError, match="GTC"):
        Order(
            order_id="gtc-market",
            trade_date="2024-01-02",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=10.0,
            order_type=OrderType.MARKET,
            tif=TimeInForce.GTC,
            reason="unit_test",
        )


def test_order_accepts_cancel_request_with_zero_quantity() -> None:
    order = Order(
        order_id="cancel-gtc",
        trade_date="2024-01-03",
        symbol="AAA.SZ",
        side=ExecutionSide.BUY,
        quantity=0.0,
        order_type=OrderType.MARKET,
        tif=TimeInForce.DAY,
        cancel_target_order_id="buy-gtc-old",
        reason="unit_test",
    )

    assert order.cancel_target_order_id == "buy-gtc-old"
    assert order.quantity == 0.0


def test_order_rejects_invalid_cancel_quantity() -> None:
    with pytest.raises(ValueError, match="quantity=0"):
        Order(
            order_id="cancel-invalid",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=1.0,
            order_type=OrderType.MARKET,
            tif=TimeInForce.DAY,
            cancel_target_order_id="buy-gtc-old",
            reason="unit_test",
        )


def test_order_rejects_mixed_cancel_and_replace_targets() -> None:
    with pytest.raises(ValueError, match="mutually exclusive"):
        Order(
            order_id="replace-invalid",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=10.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.GTC,
            limit_price=10.0,
            cancel_target_order_id="buy-gtc-old",
            replace_target_order_id="buy-gtc-old",
            reason="unit_test",
        )


def test_order_accepts_modify_request_for_pending_gtc_limit() -> None:
    order = Order(
        order_id="modify-gtc",
        trade_date="2024-01-03",
        symbol="AAA.SZ",
        side=ExecutionSide.BUY,
        quantity=8.0,
        order_type=OrderType.LIMIT,
        tif=TimeInForce.GTC,
        limit_price=10.2,
        modify_target_order_id="buy-gtc-old",
        reason="unit_test",
    )

    assert order.modify_target_order_id == "buy-gtc-old"
    assert order.limit_price == pytest.approx(10.2)


def test_order_rejects_modify_request_without_gtc_limit_shape() -> None:
    with pytest.raises(ValueError, match="order_type=LIMIT"):
        Order(
            order_id="modify-invalid-type",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=8.0,
            order_type=OrderType.MARKET,
            tif=TimeInForce.GTC,
            modify_target_order_id="buy-gtc-old",
            reason="unit_test",
        )

    with pytest.raises(ValueError, match="tif=GTC"):
        Order(
            order_id="modify-invalid-tif",
            trade_date="2024-01-03",
            symbol="AAA.SZ",
            side=ExecutionSide.BUY,
            quantity=8.0,
            order_type=OrderType.LIMIT,
            tif=TimeInForce.DAY,
            limit_price=10.2,
            modify_target_order_id="buy-gtc-old",
            reason="unit_test",
        )
