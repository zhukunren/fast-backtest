from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd
import pytest

from engine_v2 import EngineRequest, RunSpec, run_backtest_v2_interleaved
from engine_v2.accounting import LongOnlyAccountingPolicy
from engine_v2.analytics import DefaultAnalyticsPolicy
from engine_v2.data import CorporateActions, MarketDataBundle, PricePanel, TradingCalendar
from engine_v2.api.interleaved_runner import _can_reuse_prefix_evaluation, _supports_incremental_context
from engine_v2.api.runner import run_backtest_v2
from engine_v2.api.pipeline import PipelineEvaluation, evaluate_orders
from engine_v2.domain import (
    ExecutionSide,
    ExecutionTiming,
    Frequency,
    IntentSide,
    OrderType,
    PositionSide,
    SignalIntent,
    TimeInForce,
)
from engine_v2.domain.orders import Order
from engine_v2.domain.positions import PositionLot
from engine_v2.domain.snapshots import DailyLedgerSnapshot
from engine_v2.execution import LongOnlyNextOpenExecutionPolicy
from engine_v2.portfolio import PortfolioBuildResult, PortfolioContext, TopNEqualWeightPortfolioPolicy


pytestmark = pytest.mark.unit


@dataclass(slots=True)
class _StaticStrategy:
    intents: tuple[SignalIntent, ...]

    def generate_intents(self, *, run_spec, market_data):
        del run_spec, market_data
        return self.intents


@dataclass(slots=True)
class _BuyThenRecordPolicy:
    contexts: list[PortfolioContext] = field(default_factory=list)

    def build_orders(self, *, intents, context: PortfolioContext):
        self.contexts.append(context)
        day = context.metadata["context_trade_date"]
        if day == "2024-01-02":
            return PortfolioBuildResult(
                orders=(
                    Order(
                        order_id="buy-aaa",
                        trade_date="2024-01-02",
                        symbol="AAA.SZ",
                        side=ExecutionSide.BUY,
                        quantity=10.0,
                        order_type=OrderType.MARKET,
                        reason="unit_interleaved_buy",
                        metadata={"order_sequence": 1, "reserved_cash": 100.0},
                    ),
                )
            )
        return PortfolioBuildResult()


@dataclass(slots=True)
class _RecordingAccountingPolicy:
    inner: LongOnlyAccountingPolicy = field(default_factory=LongOnlyAccountingPolicy)
    seen_price_frame_keys: list[tuple[str, ...]] = field(default_factory=list)

    def build_ledger(self, *, orders=(), fills=(), rejections=(), market_data=None, run_spec=None):
        self.seen_price_frame_keys.append(tuple(sorted(market_data.prices.frames, key=str.casefold)))
        return self.inner.build_ledger(
            orders=orders,
            fills=fills,
            rejections=rejections,
            market_data=market_data,
            run_spec=run_spec,
        )


@dataclass(slots=True)
class _RecordingCorporateActionAccountingPolicy:
    inner: LongOnlyAccountingPolicy = field(default_factory=LongOnlyAccountingPolicy)
    seen_action_rows: list[tuple[str, ...]] = field(default_factory=list)

    def build_ledger(self, *, orders=(), fills=(), rejections=(), market_data=None, run_spec=None):
        actions = market_data.corporate_actions.events.get("split") if market_data.corporate_actions else None
        if isinstance(actions, pd.DataFrame) and not actions.empty:
            rows = tuple(
                f"{row.symbol}:{pd.Timestamp(row.effective_date).strftime('%Y-%m-%d')}"
                for row in actions[["symbol", "effective_date"]].itertuples(index=False)
            )
        else:
            rows = ()
        self.seen_action_rows.append(rows)
        return self.inner.build_ledger(
            orders=orders,
            fills=fills,
            rejections=rejections,
            market_data=market_data,
            run_spec=run_spec,
        )


def test_interleaved_runner_feeds_actual_ledger_state_into_next_day_portfolio_context() -> None:
    policy = _BuyThenRecordPolicy()
    request = EngineRequest(
        run_spec=RunSpec(
            start_date="2024-01-02",
            end_date="2024-01-04",
            universe=("AAA.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=1_000.0,
        ),
        strategy=_StaticStrategy(
            intents=(
                SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 1.0),
                SignalIntent("2024-01-03", "AAA.SZ", IntentSide.LONG, 1.0),
            )
        ),
        market_data=_make_market_data(),
        portfolio_policy=policy,
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
    )

    result = run_backtest_v2_interleaved(request)

    assert result.run_id.startswith("engine_v2_interleaved:")
    assert len(result.orders) == 1
    assert len(result.fills) == 1
    assert result.fills[0].trade_date == "2024-01-03"
    assert len(policy.contexts) == 3

    first_context, second_context, third_context = policy.contexts
    assert first_context.metadata["context_trade_date"] == "2024-01-02"
    assert first_context.cash == pytest.approx(1_000.0)
    assert first_context.existing_positions == ()

    assert second_context.metadata["context_trade_date"] == "2024-01-03"
    assert second_context.metadata["context_source"] == "execution_accounting_prefix"
    assert second_context.cash == pytest.approx(900.0)
    assert second_context.margin_debt == pytest.approx(0.0)
    assert second_context.margin_headroom == pytest.approx(0.0)
    assert len(second_context.existing_positions) == 1
    assert second_context.existing_positions[0].symbol == "AAA.SZ"
    assert second_context.existing_positions[0].quantity == pytest.approx(10.0)

    assert third_context.metadata["context_trade_date"] == "2024-01-04"
    assert third_context.cash == pytest.approx(900.0)
    assert third_context.existing_positions[0].quantity == pytest.approx(10.0)
    assert third_context.metadata["context_prefix_evaluation_reused"] is True
    assert third_context.metadata["context_prefix_evaluation_refresh_count"] == 2
    assert third_context.metadata["context_prefix_evaluation_reuse_count"] == 1


def test_interleaved_prefix_evaluation_uses_only_relevant_price_frames() -> None:
    accounting_policy = _RecordingAccountingPolicy()
    request = EngineRequest(
        run_spec=RunSpec(
            start_date="2024-01-02",
            end_date="2024-01-04",
            universe=("AAA.SZ", "BBB.SZ"),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=1_000.0,
        ),
        strategy=_StaticStrategy(
            intents=(SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 1.0),)
        ),
        market_data=_make_wide_market_data(),
        portfolio_policy=_BuyThenRecordPolicy(),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=accounting_policy,
    )

    result = run_backtest_v2_interleaved(request)

    assert result.run_id.startswith("engine_v2_interleaved:")
    assert accounting_policy.seen_price_frame_keys[:2] == [(), ("AAA.SZ",)]
    assert accounting_policy.seen_price_frame_keys[-1] == ("AAA.SZ", "BBB.SZ")


def test_interleaved_prefix_evaluation_truncates_effective_date_corporate_actions() -> None:
    accounting_policy = _RecordingCorporateActionAccountingPolicy()
    request = EngineRequest(
        run_spec=RunSpec(
            start_date="2024-01-02",
            end_date="2024-01-04",
            universe=("AAA.SZ", "BBB.SZ"),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=1_000.0,
        ),
        strategy=_StaticStrategy(
            intents=(SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 1.0),)
        ),
        market_data=_make_market_data_with_corporate_actions(),
        portfolio_policy=_BuyThenRecordPolicy(),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=accounting_policy,
    )

    result = run_backtest_v2_interleaved(request)

    assert result.request.metadata["interleaved_prefix_evaluation_refresh_count"] == 2
    assert result.request.metadata["interleaved_prefix_evaluation_reuse_count"] == 1
    assert accounting_policy.seen_action_rows[:2] == [(), ("AAA.SZ:2024-01-02",)]


def test_interleaved_incremental_context_matches_batch_orders_without_prefix_replay() -> None:
    request = EngineRequest(
        run_spec=RunSpec(
            start_date="2024-01-02",
            end_date="2024-01-04",
            universe=("AAA.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=1_000.0,
        ),
        strategy=_StaticStrategy(
            intents=(
                SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 1.0),
                SignalIntent("2024-01-03", "AAA.SZ", IntentSide.EXIT_LONG, 1.0),
            )
        ),
        market_data=_make_market_data(),
        portfolio_policy=TopNEqualWeightPortfolioPolicy(top_n=1, lot_size=1),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )

    batch = run_backtest_v2(request)
    interleaved = run_backtest_v2_interleaved(request)
    authoritative = evaluate_orders(request, orders=interleaved.orders)

    assert [(order.trade_date, order.symbol, order.side, order.quantity) for order in interleaved.orders] == [
        (order.trade_date, order.symbol, order.side, order.quantity) for order in batch.orders
    ]
    assert _fill_signature(interleaved.fills) == _fill_signature(authoritative.fills)
    assert _ledger_signature(interleaved.ledger) == _ledger_signature(authoritative.ledger)
    assert _position_signature(interleaved.positions_end) == _position_signature(authoritative.positions_end)
    assert _rejection_signature(interleaved.rejections) == _rejection_signature(authoritative.rejections)
    assert interleaved.request.metadata["interleaved_prefix_evaluation_refresh_count"] == 0
    assert interleaved.request.metadata["interleaved_prefix_evaluation_reuse_count"] == 3


def test_interleaved_incremental_context_guard_excludes_advanced_cash_semantics() -> None:
    request = EngineRequest(
        run_spec=RunSpec(
            start_date="2024-01-02",
            end_date="2024-01-04",
            universe=("AAA.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=1_000.0,
            max_margin_loan=100.0,
        ),
        strategy=_StaticStrategy(intents=()),
        market_data=_make_market_data(),
        portfolio_policy=TopNEqualWeightPortfolioPolicy(top_n=1, lot_size=1),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
    )

    assert _supports_incremental_context(request) is False


def test_interleaved_incremental_context_guard_requires_next_open_portfolio_timing() -> None:
    request = EngineRequest(
        run_spec=RunSpec(
            start_date="2024-01-02",
            end_date="2024-01-04",
            universe=("AAA.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=1_000.0,
        ),
        strategy=_StaticStrategy(intents=()),
        market_data=_make_market_data(),
        portfolio_policy=TopNEqualWeightPortfolioPolicy(top_n=1, lot_size=1, sell_timing="signal_close"),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1, sell_timing="signal_close"),
        accounting_policy=LongOnlyAccountingPolicy(),
    )

    assert _supports_incremental_context(request) is False


def test_prefix_evaluation_reuse_guard_blocks_time_dependent_state() -> None:
    stable = PipelineEvaluation(
        ledger=(_snapshot(pending_proceeds=0.0, margin_loan=0.0),),
        positions_end=(
            PositionLot(
                symbol="AAA.SZ",
                side=PositionSide.LONG,
                open_date="2024-01-03",
                quantity=10.0,
                cost_basis=10.0,
            ),
        ),
    )
    blocked = PipelineEvaluation(ledger=(_snapshot(blocked_cash=100.0, pending_proceeds=0.0, margin_loan=0.0),))
    pending = PipelineEvaluation(ledger=(_snapshot(blocked_cash=0.0, pending_proceeds=120.0, margin_loan=0.0),))
    margin = PipelineEvaluation(ledger=(_snapshot(blocked_cash=0.0, pending_proceeds=0.0, margin_loan=50.0),))
    gtc_order = Order(
        order_id="gtc",
        trade_date="2024-01-02",
        symbol="AAA.SZ",
        side=ExecutionSide.BUY,
        quantity=10.0,
        order_type=OrderType.LIMIT,
        tif=TimeInForce.GTC,
        limit_price=9.5,
    )

    assert _can_reuse_prefix_evaluation(stable, orders=()) is True
    assert _can_reuse_prefix_evaluation(blocked, orders=()) is False
    assert _can_reuse_prefix_evaluation(pending, orders=()) is False
    assert _can_reuse_prefix_evaluation(margin, orders=()) is False
    assert _can_reuse_prefix_evaluation(stable, orders=(gtc_order,)) is False


def _make_market_data() -> MarketDataBundle:
    frame = pd.DataFrame(
        {
            "trade_date": [
                pd.Timestamp("2024-01-02"),
                pd.Timestamp("2024-01-03"),
                pd.Timestamp("2024-01-04"),
            ],
            "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
            "open": [10.0, 10.0, 10.0],
            "close": [10.0, 10.0, 10.0],
            "ask_price": [10.0, 10.0, 10.0],
            "bid_price": [10.0, 10.0, 10.0],
            "ask_volume": [1_000.0, 1_000.0, 1_000.0],
            "bid_volume": [1_000.0, 1_000.0, 1_000.0],
            "volume": [1_000.0, 1_000.0, 1_000.0],
            "is_suspended": [False, False, False],
            "is_limit_up": [False, False, False],
            "is_limit_down": [False, False, False],
        }
    )
    return MarketDataBundle(
        prices=PricePanel(frames={"AAA.SZ": frame}),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )


def _make_wide_market_data() -> MarketDataBundle:
    base = _make_market_data().prices.frames["AAA.SZ"]
    bbb = base.copy()
    bbb["stock_code"] = "BBB.SZ"
    return MarketDataBundle(
        prices=PricePanel(frames={"AAA.SZ": base, "BBB.SZ": bbb}),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )


def _make_market_data_with_corporate_actions() -> MarketDataBundle:
    market_data = _make_wide_market_data()
    actions = pd.DataFrame(
        {
            "symbol": ["AAA.SZ", "AAA.SZ", "BBB.SZ"],
            "effective_date": [
                pd.Timestamp("2024-01-02"),
                pd.Timestamp("2024-01-04"),
                pd.Timestamp("2024-01-02"),
            ],
            "ratio": [1.1, 1.2, 1.3],
        }
    )
    return MarketDataBundle(
        prices=market_data.prices,
        calendar=market_data.calendar,
        corporate_actions=CorporateActions(events={"split": actions}),
    )


def _snapshot(*, blocked_cash: float = 0.0, pending_proceeds: float, margin_loan: float) -> DailyLedgerSnapshot:
    return DailyLedgerSnapshot(
        trade_date="2024-01-03",
        cash=900.0,
        available_cash=900.0,
        blocked_cash=blocked_cash,
        pending_proceeds=pending_proceeds,
        margin_loan=margin_loan,
        margin_headroom=0.0,
        market_value_long=100.0,
        market_value_short=0.0,
        gross_exposure=100.0,
        net_exposure=100.0,
        realized_pnl=0.0,
        unrealized_pnl=0.0,
        equity=1_000.0,
    )


def _fill_signature(fills) -> tuple[tuple[object, ...], ...]:
    return tuple(
        (
            fill.order_id,
            fill.trade_date,
            fill.symbol,
            fill.side,
            round(float(fill.quantity), 8),
            round(float(fill.price), 8),
            round(float(fill.gross_amount), 8),
            round(float(fill.fees), 8),
            round(float(fill.taxes), 8),
        )
        for fill in fills
    )


def _ledger_signature(ledger) -> tuple[tuple[object, ...], ...]:
    return tuple(
        (
            row.trade_date,
            round(float(row.cash), 8),
            round(float(row.blocked_cash), 8),
            round(float(row.available_cash), 8),
            round(float(row.pending_proceeds), 8),
            round(float(row.market_value_long), 8),
            round(float(row.realized_pnl), 8),
            round(float(row.unrealized_pnl), 8),
            round(float(row.equity), 8),
        )
        for row in ledger
    )


def _position_signature(positions) -> tuple[tuple[object, ...], ...]:
    return tuple(
        (
            position.symbol,
            position.side,
            position.open_date,
            round(float(position.quantity), 8),
            round(float(position.cost_basis), 8),
        )
        for position in positions
    )


def _rejection_signature(rejections) -> tuple[tuple[object, ...], ...]:
    return tuple(
        (
            rejection.order_id,
            rejection.stage,
            rejection.trade_date,
            rejection.symbol,
            rejection.side,
            round(float(rejection.requested_quantity), 8),
            rejection.reason_code,
        )
        for rejection in rejections
    )
