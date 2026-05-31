"""Interleaved Engine V2 runner.

This runner keeps the existing batch strategy/execution/accounting policies,
but calls portfolio construction one trading day at a time with context derived
from the latest authoritative execution/accounting prefix.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from itertools import groupby
from typing import Any, Mapping, Sequence

import pandas as pd
from pandas.api.types import is_datetime64_any_dtype

from engine_v2.core.errors import InvalidEngineRequestError
from engine_v2.accounting.book import LongOnlyAccountingPolicy
from engine_v2.accounting.lot_matcher import consume_long_lots, open_long_lot
from engine_v2.accounting.snapshots import build_daily_snapshot
from engine_v2.accounting.valuation import ClosePriceValuation
from engine_v2.data.bundle import (
    BenchmarkSeries,
    CorporateActions,
    MarketDataBundle,
    PricePanel,
    TradingCalendar,
    UniverseInfo,
)
from engine_v2.domain.cashflow import PendingCashBucket, pending_cash_total
from engine_v2.domain.enums import ExecutionSide, ExecutionTiming, Frequency, OrderType, TimeInForce
from engine_v2.domain.fills import Fill
from engine_v2.domain.intents import IntentLike
from engine_v2.domain.orders import Order
from engine_v2.domain.positions import PositionLot
from engine_v2.domain.rejections import OrderRejection
from engine_v2.domain.snapshots import DailyLedgerSnapshot
from engine_v2.execution import LongOnlyNextOpenExecutionPolicy
from engine_v2.execution.attempt_decisions import build_long_only_fill_metadata, decide_long_only_attempt_quantity
from engine_v2.execution.attempt_orchestration import _AttemptRuntimeState
from engine_v2.execution.margin import (
    accrue_margin_interest,
    close_intraday_credit_day,
    effective_max_margin_loan,
)
from engine_v2.execution.terminal_rejections import (
    prepare_next_bar_attempt_context,
    reject_long_only_non_fill_attempt,
    reject_long_only_unfilled_residual,
    reject_missing_next_bar_attempt,
    reject_preflight_attempt,
)
from engine_v2.portfolio.context import PortfolioContext
from engine_v2.portfolio.position_limits import MaxPositionsPortfolioPolicy
from engine_v2.portfolio.order_builder import TopNEqualWeightPortfolioPolicy

from .models import EngineRequest, RunResult, RunSpec
from .pipeline import (
    PipelineEvaluation,
    build_run_id,
    build_run_result,
    evaluate_orders,
    normalize_portfolio_output,
)


def run_backtest_v2_interleaved(request: EngineRequest) -> RunResult:
    """Execute V2 with daily portfolio construction and ledger-fed context."""

    _validate_interleaved_request(request)
    intents = tuple(
        sorted(
            request.strategy.generate_intents(
                run_spec=request.run_spec,
                market_data=request.market_data,
            ),
            key=_intent_sort_key,
        )
    )
    intents_by_date = _group_intents_by_date(intents)
    trade_dates = _resolve_run_trade_dates(request=request)
    orders: list[Order] = []
    portfolio_rejections: list[OrderRejection] = []
    prefix_cache = _PrefixEvaluationCache()
    incremental_context = _IncrementalContextState.from_request(request)

    for trade_date in trade_dates:
        if incremental_context is not None:
            incremental_context.advance_to(trade_date)
            prefix_cache.trade_date = trade_date
            prefix_cache.last_reused = True
            prefix_cache.reuse_count += 1
            context = incremental_context.build_context(
                request=request,
                trade_date=trade_date,
                orders=orders,
                portfolio_rejections=portfolio_rejections,
                prefix_cache=prefix_cache,
            )
            prefix_cache.evaluation = incremental_context.pipeline_evaluation(
                portfolio_rejections=portfolio_rejections,
            )
        else:
            context = _build_context_for_date(
                request=request,
                trade_date=trade_date,
                orders=orders,
                portfolio_rejections=portfolio_rejections,
                prefix_cache=prefix_cache,
            )
        day_intents = intents_by_date.get(trade_date, ())
        portfolio_output = request.portfolio_policy.build_orders(intents=day_intents, context=context)
        portfolio_result = normalize_portfolio_output(portfolio_output)
        orders.extend(portfolio_result.orders)
        portfolio_rejections.extend(portfolio_result.rejections)
        if incremental_context is not None:
            if incremental_context.can_accept_orders(portfolio_result.orders, portfolio_result.rejections):
                incremental_context.add_orders(portfolio_result.orders)
            else:
                incremental_context = None
                prefix_cache = _PrefixEvaluationCache()

    if incremental_context is not None:
        final_evaluation = incremental_context.finalize(portfolio_rejections=portfolio_rejections)
    else:
        final_evaluation = evaluate_orders(
            request,
            orders=tuple(orders),
            portfolio_rejections=tuple(portfolio_rejections),
        )
    return build_run_result(
        _with_interleaved_run_metadata(request, prefix_cache=prefix_cache),
        run_id=build_run_id(request, prefix="engine_v2_interleaved"),
        intents=intents,
        orders=tuple(orders),
        evaluation=final_evaluation,
    )


def _validate_interleaved_request(request: EngineRequest) -> None:
    if request.run_spec.frequency is not Frequency.DAILY:
        raise InvalidEngineRequestError("run_backtest_v2_interleaved currently supports frequency=DAILY only.")
    if request.run_spec.execution_timing is not ExecutionTiming.NEXT_OPEN:
        raise InvalidEngineRequestError("run_backtest_v2_interleaved currently supports execution_timing=NEXT_OPEN only.")
    if not request.market_data.calendar.trade_dates:
        raise InvalidEngineRequestError("run_backtest_v2_interleaved requires market_data.calendar.trade_dates.")


def _build_context_for_date(
    *,
    request: EngineRequest,
    trade_date: str,
    orders: Sequence[Order],
    portfolio_rejections: Sequence[OrderRejection],
    prefix_cache: "_PrefixEvaluationCache",
) -> PortfolioContext:
    prefix_evaluation = _evaluate_prefix_for_context(
        request=request,
        trade_date=trade_date,
        orders=orders,
        portfolio_rejections=portfolio_rejections,
        prefix_cache=prefix_cache,
    )
    snapshot = _latest_snapshot(prefix_evaluation.ledger)
    cash = request.run_spec.initial_cash if snapshot is None else float(snapshot.available_cash)
    return PortfolioContext(
        run_spec=request.run_spec,
        market_data=request.market_data,
        existing_positions=prefix_evaluation.positions_end,
        cash=cash,
        equity=request.run_spec.initial_cash if snapshot is None else float(snapshot.equity),
        pending_proceeds=_pending_buckets_from_snapshot(snapshot),
        margin_headroom=None if snapshot is None else float(snapshot.margin_headroom),
        margin_debt=0.0 if snapshot is None else float(snapshot.margin_loan),
        metadata={
            "runner_mode": "interleaved",
            "context_trade_date": trade_date,
            "context_source": "execution_accounting_prefix",
            "context_prefix_evaluation_reused": bool(prefix_cache.last_reused),
            "context_prefix_evaluation_refresh_count": int(prefix_cache.refresh_count),
            "context_prefix_evaluation_reuse_count": int(prefix_cache.reuse_count),
            "context_order_count": len(orders),
            "context_fill_count": len(prefix_evaluation.fills),
            "context_rejection_count": len(prefix_evaluation.rejections),
            "last_exit_dates_by_symbol": _last_exit_dates_by_symbol(prefix_evaluation.fills),
            **_ledger_curve_metadata(prefix_evaluation.ledger, snapshot=snapshot),
            **_snapshot_metadata(snapshot),
        },
    )


@dataclass(slots=True)
class _PrefixEvaluationCache:
    order_count: int = -1
    portfolio_rejection_count: int = -1
    trade_date: str = ""
    evaluation: PipelineEvaluation | None = None
    market_data_cache: "_MarketDataTruncationCache" = field(default_factory=lambda: _MarketDataTruncationCache())
    refresh_count: int = 0
    reuse_count: int = 0
    last_reused: bool = False


@dataclass(slots=True)
class _MarketDataTruncationCache:
    price_frames: dict[tuple[int, int], tuple[pd.DatetimeIndex, pd.DataFrame]] = field(default_factory=dict)


@dataclass(slots=True)
class _IncrementalContextState:
    request: EngineRequest
    execution_policy: LongOnlyNextOpenExecutionPolicy
    valuation: ClosePriceValuation
    settlement_lag: int
    max_margin_loan: float
    margin_interest_daily_rate: float
    intraday_credit_limit: float
    long_maintenance_margin_ratio: float
    house_maintenance_margin_buffer_ratio: float
    calendar_trade_dates: tuple[str, ...]
    settled_cash: float
    pending_proceeds: tuple[PendingCashBucket, ...] = ()
    intraday_credit_used: float = 0.0
    margin_loan: float = 0.0
    realized_pnl: float = 0.0
    open_lots: dict[str, tuple[PositionLot, ...]] = field(default_factory=dict)
    open_positions: dict[str, float] = field(default_factory=dict)
    pending_attempts: list["_PendingIncrementalAttempt"] = field(default_factory=list)
    cash_reservations: list["_IncrementalCashReservation"] = field(default_factory=list)
    remaining_liquidity_by_bar: dict[tuple[str, str, str], float] = field(default_factory=dict)
    runtime_state: _AttemptRuntimeState = field(default_factory=_AttemptRuntimeState)
    fills: list[Fill] = field(default_factory=list)
    rejections: list[OrderRejection] = field(default_factory=list)
    ledger: list[DailyLedgerSnapshot] = field(default_factory=list)
    positions_end: tuple[PositionLot, ...] = ()
    last_processed_date: str | None = None

    @classmethod
    def from_request(cls, request: EngineRequest) -> "_IncrementalContextState | None":
        if not _supports_incremental_context(request):
            return None
        execution_policy = request.execution_policy
        assert isinstance(execution_policy, LongOnlyNextOpenExecutionPolicy)
        margin_buffer_ratio = execution_policy._resolve_margin_buffer_ratio(run_spec=request.run_spec)
        max_margin_loan = effective_max_margin_loan(
            max_margin_loan=execution_policy._resolve_max_margin_loan(run_spec=request.run_spec),
            margin_buffer_ratio=margin_buffer_ratio,
        )
        return cls(
            request=request,
            execution_policy=execution_policy,
            valuation=ClosePriceValuation(close_col=getattr(request.accounting_policy, "close_col", "close")),
            settlement_lag=execution_policy._resolve_settlement_lag(run_spec=request.run_spec),
            max_margin_loan=max_margin_loan,
            margin_interest_daily_rate=execution_policy._resolve_margin_interest_daily_rate(run_spec=request.run_spec),
            intraday_credit_limit=execution_policy._resolve_intraday_credit_limit(run_spec=request.run_spec),
            long_maintenance_margin_ratio=execution_policy._resolve_long_maintenance_margin_ratio(run_spec=request.run_spec),
            house_maintenance_margin_buffer_ratio=execution_policy._resolve_house_maintenance_margin_buffer_ratio(
                run_spec=request.run_spec
            ),
            calendar_trade_dates=_resolve_calendar_trade_dates_for_market_data(request.market_data),
            settled_cash=float(request.run_spec.initial_cash),
            runtime_state=_AttemptRuntimeState(),
        )

    def can_accept_orders(
        self,
        orders: Sequence[Order],
        portfolio_rejections: Sequence[OrderRejection],
    ) -> bool:
        return (
            all(_is_incremental_order_supported(order) for order in orders)
            and all(_is_incremental_portfolio_rejection_supported(rejection) for rejection in portfolio_rejections)
        )

    def add_orders(self, orders: Sequence[Order]) -> None:
        for order in orders:
            prepared = self.execution_policy._prepare_orders_for_execution(orders=(order,))[0]
            self.runtime_state.remaining_quantity_by_order[prepared.order_id] = float(prepared.quantity)
            self.runtime_state.filled_quantity_by_order_id[prepared.order_id] = 0.0
            next_bar = self._next_bar_for_order(prepared)
            self._add_cash_reservation(order=prepared, next_bar=next_bar)
            attempt = _PendingIncrementalAttempt(
                order=prepared,
                next_bar=next_bar,
                execution_date=None if next_bar is None else str(next_bar["trade_date"]),
                candidate_trade_dates=() if next_bar is None else (str(next_bar["trade_date"]),),
            )
            self.pending_attempts.append(attempt)
        self.pending_attempts.sort(key=self.execution_policy._attempt_sort_key)
        self._refresh_latest_snapshot_for_new_reservations(orders=orders)

    def _add_cash_reservation(self, *, order: Order, next_bar: dict[str, object] | None) -> None:
        if order.side is not ExecutionSide.BUY or next_bar is None:
            return
        reserved_cash = _reserved_cash_for_order(order)
        if reserved_cash <= 0:
            return
        self.cash_reservations.append(
            _IncrementalCashReservation(
                order_id=order.order_id,
                trade_date=order.trade_date,
                release_date=str(next_bar["trade_date"]),
                amount=reserved_cash,
            )
        )

    def _refresh_latest_snapshot_for_new_reservations(self, *, orders: Sequence[Order]) -> None:
        if not orders or not self.ledger:
            return
        trade_dates = {order.trade_date for order in orders}
        if self.ledger[-1].trade_date not in trade_dates:
            return
        self.ledger[-1] = self._build_snapshot(self.ledger[-1].trade_date)

    def advance_to(self, trade_date: str) -> None:
        for date in self._dates_to_process(trade_date):
            self._process_execution_date(date)
            self._close_accounting_day(date)
            self.last_processed_date = date

    def build_context(
        self,
        *,
        request: EngineRequest,
        trade_date: str,
        orders: Sequence[Order],
        portfolio_rejections: Sequence[OrderRejection],
        prefix_cache: _PrefixEvaluationCache,
    ) -> PortfolioContext:
        snapshot = self.ledger[-1] if self.ledger else None
        return PortfolioContext(
            run_spec=request.run_spec,
            market_data=request.market_data,
            existing_positions=self.positions_end,
            cash=request.run_spec.initial_cash if snapshot is None else float(snapshot.available_cash),
            equity=request.run_spec.initial_cash if snapshot is None else float(snapshot.equity),
            pending_proceeds=self.pending_proceeds,
            margin_headroom=None if snapshot is None else float(snapshot.margin_headroom),
            margin_debt=0.0 if snapshot is None else float(snapshot.margin_loan),
            metadata={
                "runner_mode": "interleaved",
                "context_trade_date": trade_date,
                "context_source": "incremental_execution_accounting_state",
                "context_prefix_evaluation_reused": True,
                "context_prefix_evaluation_refresh_count": int(prefix_cache.refresh_count),
                "context_prefix_evaluation_reuse_count": int(prefix_cache.reuse_count),
                "context_order_count": len(orders),
                "context_fill_count": len(self.fills),
                "context_rejection_count": len(self.rejections) + len(portfolio_rejections),
                "last_exit_dates_by_symbol": _last_exit_dates_by_symbol(self.fills),
                **_ledger_curve_metadata(self.ledger, snapshot=snapshot),
                **_snapshot_metadata(snapshot),
            },
        )

    def pipeline_evaluation(
        self,
        *,
        portfolio_rejections: Sequence[OrderRejection] = (),
    ) -> PipelineEvaluation:
        return PipelineEvaluation(
            fills=tuple(self.fills),
            events=(),
            rejections=tuple(portfolio_rejections) + tuple(self.rejections),
            ledger=tuple(self.ledger),
            positions_end=self.positions_end,
        )

    def finalize(
        self,
        *,
        portfolio_rejections: Sequence[OrderRejection] = (),
    ) -> PipelineEvaluation:
        self._finalize_pending_attempts()
        self._extend_ledger_to_final_date(rejections=portfolio_rejections)
        return self.pipeline_evaluation(portfolio_rejections=portfolio_rejections)

    def _dates_to_process(self, trade_date: str) -> tuple[str, ...]:
        start_date = str(self.request.run_spec.start_date)
        if self.last_processed_date is None:
            return tuple(date for date in self.calendar_trade_dates if start_date <= date <= trade_date)
        return tuple(date for date in self.calendar_trade_dates if self.last_processed_date < date <= trade_date)

    def _process_execution_date(self, trade_date: str) -> None:
        self.settled_cash, self.pending_proceeds, self.intraday_credit_used, self.margin_loan = (
            self.execution_policy._roll_cash_state_to_execution_date(
                settled_cash=self.settled_cash,
                pending_proceeds=self.pending_proceeds,
                intraday_credit_used=self.intraday_credit_used,
                margin_loan=self.margin_loan,
                max_margin_loan=self.max_margin_loan,
                from_date=self.runtime_state.active_execution_date,
                to_date=trade_date,
                trade_dates=self.calendar_trade_dates,
                margin_interest_daily_rate=self.margin_interest_daily_rate,
            )
        )
        self.runtime_state.active_execution_date = trade_date
        remaining: list[_PendingIncrementalAttempt] = []
        for attempt in self.pending_attempts:
            if attempt.execution_date is None or attempt.execution_date > trade_date:
                remaining.append(attempt)
                continue
            self._execute_attempt(attempt)
        self.pending_attempts = sorted(remaining, key=self.execution_policy._attempt_sort_key)

    def _finalize_pending_attempts(self) -> None:
        for attempt in sorted(self.pending_attempts, key=self.execution_policy._attempt_sort_key):
            if attempt.execution_date is not None:
                self._process_future_attempt(attempt)
                continue
            self._reject_no_next_bar_attempt(attempt)
        self.pending_attempts = []

    def _process_future_attempt(self, attempt: "_PendingIncrementalAttempt") -> None:
        if attempt.execution_date is None:
            return
        for date in self._dates_to_process(attempt.execution_date):
            self._process_execution_date(date)
            self._close_accounting_day(date)
            self.last_processed_date = date

    def _reject_no_next_bar_attempt(self, attempt: "_PendingIncrementalAttempt") -> None:
        prepared_attempt = self.execution_policy._prepare_execution_attempt(
            attempt=attempt,
            control_actions={},
            runtime_state=self.runtime_state,
        )
        if prepared_attempt is None:
            return
        original_order = prepared_attempt.original_order
        order = prepared_attempt.order
        attempt_metadata = dict(prepared_attempt.attempt_metadata)
        self.rejections.append(
            self.execution_policy._build_attempt_rejection(
                order=order,
                attempt=attempt,
                reason_code="no_next_bar",
                message="No tradable next bar was available after the signal date.",
                metadata=attempt_metadata,
            )
        )
        self.runtime_state.remaining_quantity_by_order[original_order.order_id] = 0.0

    def _extend_ledger_to_final_date(self, *, rejections: Sequence[OrderRejection]) -> None:
        final_date = self._resolve_final_ledger_date(rejections=rejections)
        if final_date is None:
            return
        for date in self._dates_to_process(final_date):
            self._process_execution_date(date)
            self._close_accounting_day(date)
            self.last_processed_date = date

    def _resolve_final_ledger_date(self, *, rejections: Sequence[OrderRejection]) -> str | None:
        candidate_dates = [str(self.request.run_spec.end_date)]
        candidate_dates.extend(str(fill.trade_date) for fill in self.fills)
        for fill in self.fills:
            if fill.side is not ExecutionSide.SELL:
                continue
            release_date = _cash_settlement_date(
                trade_date=str(fill.trade_date),
                trade_dates=self.calendar_trade_dates,
                settlement_lag=self.settlement_lag,
            )
            if release_date is not None:
                candidate_dates.append(release_date)
        all_rejections = tuple(rejections) + tuple(self.rejections)
        candidate_dates.extend(
            _effective_rejection_date(rejection=rejection, trade_dates=self.calendar_trade_dates)
            for rejection in all_rejections
        )
        filtered = [date for date in candidate_dates if date]
        if not filtered:
            return None
        requested = max(filtered)
        available = [date for date in self.calendar_trade_dates if date <= requested]
        return available[-1] if available else None

    def _execute_attempt(self, attempt: "_PendingIncrementalAttempt") -> None:
        prepared_attempt = self.execution_policy._prepare_execution_attempt(
            attempt=attempt,
            control_actions={},
            runtime_state=self.runtime_state,
        )
        if prepared_attempt is None:
            return
        original_order = prepared_attempt.original_order
        order = prepared_attempt.order
        attempt_metadata = prepared_attempt.attempt_metadata
        if reject_missing_next_bar_attempt(
            policy=self.execution_policy,
            original_order=original_order,
            order=order,
            attempt=attempt,
            attempt_metadata=attempt_metadata,
            runtime_state=self.runtime_state,
            rejections=self.rejections,
        ):
            return
        context = prepare_next_bar_attempt_context(
            policy=self.execution_policy,
            order=order,
            attempt=attempt,
            attempt_metadata=attempt_metadata,
            remaining_liquidity_by_bar=self.remaining_liquidity_by_bar,
        )
        if reject_preflight_attempt(
            policy=self.execution_policy,
            original_order=original_order,
            order=order,
            attempt=attempt,
            control_action=None,
            attempt_metadata=attempt_metadata,
            runtime_state=self.runtime_state,
            rejections=self.rejections,
            context=context,
        ):
            return
        decision = decide_long_only_attempt_quantity(
            policy=self.execution_policy,
            order=order,
            next_bar=context.next_bar,
            market_data=self.request.market_data,
            remaining_liquidity_before=context.remaining_liquidity_before,
            settled_cash=self.settled_cash,
            pending_proceeds=self.pending_proceeds,
            open_positions=self.open_positions,
            intraday_credit_used=self.intraday_credit_used,
            intraday_credit_limit=self.intraday_credit_limit,
            margin_loan=self.margin_loan,
            max_margin_loan=self.max_margin_loan,
            calendar_trade_dates=self.calendar_trade_dates,
            settlement_lag=self.settlement_lag,
            long_maintenance_margin_ratio=self.long_maintenance_margin_ratio,
            house_maintenance_margin_buffer_ratio=self.house_maintenance_margin_buffer_ratio,
        )
        if reject_long_only_non_fill_attempt(
            policy=self.execution_policy,
            original_order=original_order,
            order=order,
            attempt=attempt,
            control_action=None,
            attempt_metadata=attempt_metadata,
            runtime_state=self.runtime_state,
            rejections=self.rejections,
            next_bar=context.next_bar,
            decision=decision,
            house_maintenance_margin_buffer_ratio=self.house_maintenance_margin_buffer_ratio,
        ):
            return
        priced_execution = self.execution_policy._price_execution_from_depth(
            symbol=order.symbol,
            side=order.side,
            bar=context.next_bar,
            requested_quantity=decision.fill_quantity,
            remaining_liquidity=context.remaining_liquidity_before,
            limit_price=order.limit_price if order.order_type is OrderType.LIMIT else None,
        )
        fill_metadata = build_long_only_fill_metadata(
            attempt_metadata=attempt_metadata,
            order=order,
            run_execution_timing=self.request.run_spec.execution_timing,
            decision=decision,
            priced_execution=priced_execution,
            remaining_liquidity_before=context.remaining_liquidity_before,
            liquidity_pool=self.execution_policy._liquidity_pool_name(side=order.side, bar=context.next_bar),
            house_maintenance_margin_buffer_ratio=self.house_maintenance_margin_buffer_ratio,
        )
        fill_metadata["position_quantity_before"] = float(self.open_positions.get(order.symbol, 0.0))
        fill = Fill(
            fill_id=f"{order.order_id}:fill",
            order_id=order.order_id,
            trade_date=str(context.next_bar["trade_date"]),
            symbol=order.symbol,
            side=order.side,
            quantity=float(decision.fill_quantity),
            price=float(priced_execution.average_fill_price),
            gross_amount=float(priced_execution.gross_amount),
            fees=float(priced_execution.fees),
            slippage=float(priced_execution.slippage),
            taxes=float(priced_execution.taxes),
            metadata=fill_metadata,
        )
        self._apply_fill(fill)
        remaining_liquidity_after = self.execution_policy._consume_bar_liquidity(
            remaining_liquidity=context.remaining_liquidity_before,
            consumed_quantity=decision.fill_quantity,
        )
        self.remaining_liquidity_by_bar[context.liquidity_key] = remaining_liquidity_after
        self.runtime_state.filled_quantity_by_order_id[original_order.order_id] = float(
            self.runtime_state.filled_quantity_by_order_id.get(original_order.order_id, 0.0)
            + decision.fill_quantity
        )
        lineage_filled_quantity_after = self.execution_policy._lineage_filled_quantity_total(
            order=original_order,
            filled_quantity_by_order_id=self.runtime_state.filled_quantity_by_order_id,
        )
        lineage_remaining_quantity_after = max(0.0, float(original_order.quantity - lineage_filled_quantity_after))
        fill.metadata["lineage_filled_quantity_after"] = float(lineage_filled_quantity_after)
        fill.metadata["lineage_remaining_quantity_after"] = float(lineage_remaining_quantity_after)
        fill.metadata["settled_cash_after"] = float(self.settled_cash)
        fill.metadata["pending_proceeds_after"] = float(pending_cash_total(self.pending_proceeds))
        fill.metadata["position_quantity_after"] = float(self.open_positions.get(order.symbol, 0.0))
        self.fills.append(fill)
        reject_long_only_unfilled_residual(
            policy=self.execution_policy,
            original_order=original_order,
            order=order,
            attempt=attempt,
            control_action=None,
            attempt_metadata=attempt_metadata,
            runtime_state=self.runtime_state,
            rejections=self.rejections,
            next_bar=context.next_bar,
            fill_quantity=decision.fill_quantity,
            decision=decision,
            lineage_filled_quantity_after=lineage_filled_quantity_after,
            lineage_remaining_quantity_after=lineage_remaining_quantity_after,
            house_maintenance_margin_buffer_ratio=self.house_maintenance_margin_buffer_ratio,
        )

    def _apply_fill(self, fill: Fill) -> None:
        self.settled_cash, self.pending_proceeds, self.open_positions, self.intraday_credit_used, self.margin_loan = (
            self.execution_policy._apply_fill_to_state(
                side=fill.side,
                symbol=fill.symbol,
                execution_date=fill.trade_date,
                fill_quantity=fill.quantity,
                gross_amount=fill.gross_amount,
                fees=fill.fees,
                taxes=fill.taxes,
                settled_cash=self.settled_cash,
                pending_proceeds=self.pending_proceeds,
                open_positions=self.open_positions,
                intraday_credit_used=self.intraday_credit_used,
                intraday_credit_limit=self.intraday_credit_limit,
                margin_loan=self.margin_loan,
                max_margin_loan=self.max_margin_loan,
                trade_dates=self.calendar_trade_dates,
                settlement_lag=self.settlement_lag,
            )
        )
        if fill.side is ExecutionSide.BUY:
            self.open_lots[fill.symbol] = self.open_lots.get(fill.symbol, ()) + (open_long_lot(fill=fill),)
            return
        remaining, realized_delta = consume_long_lots(open_lots=self.open_lots.get(fill.symbol, ()), fill=fill)
        if remaining:
            self.open_lots[fill.symbol] = remaining
        else:
            self.open_lots.pop(fill.symbol, None)
        self.realized_pnl += realized_delta

    def _close_accounting_day(self, trade_date: str) -> None:
        self.settled_cash, self.pending_proceeds, self.intraday_credit_used, self.margin_loan = close_intraday_credit_day(
            settled_cash=self.settled_cash,
            buckets=self.pending_proceeds,
            intraday_credit_used=self.intraday_credit_used,
            margin_loan=self.margin_loan,
            max_margin_loan=self.max_margin_loan,
        )
        self.margin_loan, financing_cost = accrue_margin_interest(
            margin_loan=self.margin_loan,
            daily_interest_rate=self.margin_interest_daily_rate,
        )
        self.realized_pnl -= financing_cost
        snapshot = self._build_snapshot(trade_date)
        self.ledger.append(snapshot)
        self.positions_end = _flatten_position_lots(self.open_lots)

    def _build_snapshot(self, trade_date: str) -> DailyLedgerSnapshot:
        flat_positions = _flatten_position_lots(self.open_lots)
        market_value, unrealized_pnl = self._value_positions(positions=flat_positions, trade_date=trade_date)
        return build_daily_snapshot(
            trade_date=trade_date,
            cash=self.settled_cash,
            market_value_long=market_value,
            realized_pnl=self.realized_pnl,
            unrealized_pnl=unrealized_pnl,
            blocked_cash=self._blocked_cash_for_date(trade_date),
            pending_proceeds=pending_cash_total(self.pending_proceeds),
            intraday_credit_used=self.intraday_credit_used,
            intraday_credit_limit=self.intraday_credit_limit,
            margin_loan=self.margin_loan,
            max_margin_loan=self.max_margin_loan,
            long_maintenance_margin_ratio=self.long_maintenance_margin_ratio,
        )

    def _blocked_cash_for_date(self, trade_date: str) -> float:
        return float(sum(reservation.amount for reservation in self.cash_reservations if reservation.active_on(trade_date)))

    def _value_positions(self, *, positions: Sequence[PositionLot], trade_date: str) -> tuple[float, float]:
        market_value = 0.0
        unrealized_pnl = 0.0
        for lot in positions:
            close_price = self.valuation.close_price(
                symbol=lot.symbol,
                trade_date=trade_date,
                market_data=self.request.market_data,
            )
            quantity = float(lot.quantity)
            market_value += quantity * close_price
            unrealized_pnl += (close_price - float(lot.cost_basis)) * quantity
        return float(market_value), float(unrealized_pnl)

    def _next_bar_for_order(self, order: Order) -> dict[str, object] | None:
        bars = self.execution_policy._lookup_candidate_bars(
            symbol=order.symbol,
            trade_date=order.trade_date,
            side=order.side,
            market_data=self.request.market_data,
            max_candidates=1,
        )
        return bars[0] if bars else None


@dataclass(frozen=True, slots=True)
class _PendingIncrementalAttempt:
    order: Order
    next_bar: dict[str, object] | None
    execution_date: str | None
    attempt_index: int = 1
    attempt_count: int = 1
    candidate_trade_dates: tuple[str, ...] = ()
    is_final_attempt: bool = True


@dataclass(frozen=True, slots=True)
class _IncrementalCashReservation:
    order_id: str
    trade_date: str
    release_date: str
    amount: float

    def active_on(self, trade_date: str) -> bool:
        return self.trade_date <= trade_date < self.release_date


def _evaluate_prefix_for_context(
    *,
    request: EngineRequest,
    trade_date: str,
    orders: Sequence[Order],
    portfolio_rejections: Sequence[OrderRejection],
    prefix_cache: _PrefixEvaluationCache,
) -> PipelineEvaluation:
    if (
        prefix_cache.evaluation is not None
        and prefix_cache.order_count == len(orders)
        and prefix_cache.portfolio_rejection_count == len(portfolio_rejections)
        and _can_reuse_prefix_evaluation(prefix_cache.evaluation, orders=orders)
    ):
        prefix_cache.trade_date = trade_date
        prefix_cache.reuse_count += 1
        prefix_cache.last_reused = True
        return prefix_cache.evaluation

    prefix_symbols = _resolve_prefix_symbols(
        request=request,
        orders=orders,
        portfolio_rejections=portfolio_rejections,
        previous_evaluation=prefix_cache.evaluation,
    )
    prefix_market_data = _truncate_market_data(
        request.market_data,
        end_date=trade_date,
        symbols=prefix_symbols,
        cache=prefix_cache.market_data_cache,
    )
    prefix_run_spec = _truncate_run_spec(request.run_spec, end_date=trade_date)
    evaluation = _evaluate_prefix(
        request=request,
        orders=orders,
        portfolio_rejections=portfolio_rejections,
        market_data=prefix_market_data,
        run_spec=prefix_run_spec,
    )
    prefix_cache.order_count = len(orders)
    prefix_cache.portfolio_rejection_count = len(portfolio_rejections)
    prefix_cache.trade_date = trade_date
    prefix_cache.evaluation = evaluation
    prefix_cache.refresh_count += 1
    prefix_cache.last_reused = False
    return evaluation


def _can_reuse_prefix_evaluation(
    evaluation: PipelineEvaluation,
    *,
    orders: Sequence[Order],
) -> bool:
    if any(order.tif is TimeInForce.GTC for order in orders):
        return False
    snapshot = _latest_snapshot(evaluation.ledger)
    if snapshot is None:
        return True
    if abs(float(snapshot.blocked_cash)) > 1e-9:
        return False
    if abs(float(snapshot.pending_proceeds)) > 1e-9:
        return False
    if abs(float(snapshot.margin_loan)) > 1e-9:
        return False
    return all(str(getattr(position.side, "value", position.side)).lower() == "long" for position in evaluation.positions_end)


def _evaluate_prefix(
    *,
    request: EngineRequest,
    orders: Sequence[Order],
    portfolio_rejections: Sequence[OrderRejection],
    market_data: MarketDataBundle,
    run_spec: RunSpec,
) -> PipelineEvaluation:
    return evaluate_orders(
        request,
        orders=tuple(orders),
        portfolio_rejections=tuple(portfolio_rejections),
        market_data=market_data,
        run_spec=run_spec,
    )


def _supports_incremental_context(request: EngineRequest) -> bool:
    execution_policy = request.execution_policy
    accounting_policy = request.accounting_policy
    if type(execution_policy) is not LongOnlyNextOpenExecutionPolicy:
        return False
    if type(accounting_policy) is not LongOnlyAccountingPolicy:
        return False
    if execution_policy.buy_timing != "next_open" or execution_policy.sell_timing != "next_open":
        return False
    if (
        execution_policy._resolve_settlement_lag(run_spec=request.run_spec)
        != accounting_policy._resolve_settlement_lag(run_spec=request.run_spec)
    ):
        return False
    if _has_incremental_cash_margin_feature_override(request):
        return False
    policy = request.portfolio_policy
    if isinstance(policy, MaxPositionsPortfolioPolicy):
        policy = policy.inner
    if type(policy) is not TopNEqualWeightPortfolioPolicy:
        return False
    return policy.buy_timing == "next_open" and policy.sell_timing == "next_open"


def _has_incremental_cash_margin_feature_override(request: EngineRequest) -> bool:
    for field_name in (
        "max_margin_loan",
        "intraday_credit_limit",
        "long_maintenance_margin_ratio",
        "short_maintenance_margin_ratio",
        "house_maintenance_margin_buffer_ratio",
        "margin_interest_daily_rate",
        "margin_buffer_ratio",
        "short_borrow_daily_rate",
    ):
        if _positive_number(getattr(request.run_spec, field_name, 0.0)):
            return True
        if _positive_number(getattr(request.execution_policy, field_name, None)):
            return True
        if _positive_number(getattr(request.accounting_policy, field_name, None)):
            return True
    return bool(getattr(request.run_spec, "short_borrow_rate_tiers", ()))


def _positive_number(value: object) -> bool:
    if value is None:
        return False
    try:
        return float(value) > 0
    except (TypeError, ValueError):
        return True


def _is_incremental_order_supported(order: Order) -> bool:
    if order.tif is TimeInForce.GTC:
        return False
    if order.cancel_target_order_id is not None or order.replace_target_order_id is not None or order.modify_target_order_id is not None:
        return False
    if order.side not in {ExecutionSide.BUY, ExecutionSide.SELL}:
        return False
    return order.order_type in {OrderType.MARKET, OrderType.LIMIT}


def _is_incremental_portfolio_rejection_supported(rejection: OrderRejection) -> bool:
    return rejection.stage == "portfolio"


def _resolve_calendar_trade_dates_for_market_data(market_data: MarketDataBundle) -> tuple[str, ...]:
    if not market_data.calendar.trade_dates:
        return ()
    dates = pd.to_datetime(list(market_data.calendar.trade_dates), errors="raise")
    return tuple(sorted(pd.Timestamp(value).strftime("%Y-%m-%d") for value in dates))


def _flatten_position_lots(open_lots: Mapping[str, Sequence[PositionLot]]) -> tuple[PositionLot, ...]:
    lots: list[PositionLot] = []
    for symbol in sorted(open_lots, key=str.casefold):
        lots.extend(open_lots[symbol])
    return tuple(lots)


def _last_exit_dates_by_symbol(fills: Sequence[Fill]) -> dict[str, str]:
    exits: dict[str, str] = {}
    for fill in sorted(fills, key=lambda item: (str(item.trade_date), str(item.symbol))):
        if fill.side is not ExecutionSide.SELL:
            continue
        symbol = str(fill.symbol).strip()
        if not symbol:
            continue
        exits[symbol] = pd.Timestamp(str(fill.trade_date)).strftime("%Y-%m-%d")
    return exits


def _cash_settlement_date(*, trade_date: str, trade_dates: Sequence[str], settlement_lag: int) -> str | None:
    if settlement_lag <= 0:
        return trade_date
    if trade_date not in trade_dates:
        return None
    release_index = trade_dates.index(trade_date) + settlement_lag
    if release_index >= len(trade_dates):
        return None
    return trade_dates[release_index]


def _reserved_cash_for_order(order: Order) -> float:
    raw_reserved_cash = order.metadata.get("reserved_cash") if order.metadata else None
    if raw_reserved_cash is None:
        return 0.0
    try:
        reserved_cash = float(raw_reserved_cash)
    except (TypeError, ValueError) as exc:
        raise InvalidEngineRequestError(f"Order {order.order_id!r} reserved_cash must be numeric.") from exc
    if reserved_cash < 0:
        raise InvalidEngineRequestError(f"Order {order.order_id!r} reserved_cash must be non-negative.")
    return reserved_cash


def _effective_rejection_date(*, rejection: OrderRejection, trade_dates: Sequence[str]) -> str:
    raw_date = rejection.metadata.get("next_bar_trade_date") if rejection.metadata else None
    if raw_date is None or str(raw_date).strip() == "":
        return pd.Timestamp(rejection.trade_date).strftime("%Y-%m-%d")
    normalized = pd.Timestamp(str(raw_date)).strftime("%Y-%m-%d")
    if trade_dates and normalized > trade_dates[-1]:
        return trade_dates[-1]
    return normalized


def _with_interleaved_run_metadata(
    request: EngineRequest,
    *,
    prefix_cache: "_PrefixEvaluationCache",
) -> EngineRequest:
    return replace(
        request,
        metadata={
            **dict(request.metadata),
            "interleaved_prefix_evaluation_refresh_count": int(prefix_cache.refresh_count),
            "interleaved_prefix_evaluation_reuse_count": int(prefix_cache.reuse_count),
        },
    )


def _group_intents_by_date(intents: Sequence[IntentLike]) -> dict[str, tuple[IntentLike, ...]]:
    grouped: dict[str, tuple[IntentLike, ...]] = {}
    for trade_date, rows in groupby(sorted(intents, key=_intent_sort_key), key=lambda item: str(item.trade_date)):
        grouped[trade_date] = tuple(rows)
    return grouped


def _resolve_run_trade_dates(*, request: EngineRequest) -> tuple[str, ...]:
    dates = pd.to_datetime(list(request.market_data.calendar.trade_dates), errors="raise")
    start = pd.Timestamp(request.run_spec.start_date)
    end = pd.Timestamp(request.run_spec.end_date)
    return tuple(
        pd.Timestamp(value).strftime("%Y-%m-%d")
        for value in sorted(dates[(dates >= start) & (dates <= end)])
    )


def _truncate_run_spec(run_spec: RunSpec, *, end_date: str) -> RunSpec:
    return replace(run_spec, end_date=end_date)


def _resolve_prefix_symbols(
    *,
    request: EngineRequest,
    orders: Sequence[Order],
    portfolio_rejections: Sequence[OrderRejection],
    previous_evaluation: PipelineEvaluation | None,
) -> tuple[str, ...]:
    symbols: set[str] = set()
    symbols.update(str(order.symbol) for order in orders if str(order.symbol).strip())
    symbols.update(str(rejection.symbol) for rejection in portfolio_rejections if str(rejection.symbol).strip())
    if previous_evaluation is not None:
        symbols.update(str(fill.symbol) for fill in previous_evaluation.fills if str(fill.symbol).strip())
        symbols.update(str(position.symbol) for position in previous_evaluation.positions_end if str(position.symbol).strip())
    return tuple(sorted(symbols, key=str.casefold))


def _truncate_market_data(
    market_data: MarketDataBundle,
    *,
    end_date: str,
    symbols: Sequence[str] | None = None,
    cache: _MarketDataTruncationCache | None = None,
) -> MarketDataBundle:
    return MarketDataBundle(
        prices=PricePanel(
            frames=_truncate_price_frames(
                market_data.prices.frames,
                end_date=end_date,
                symbols=symbols,
                cache=cache,
            )
        ),
        calendar=TradingCalendar(_truncate_trade_dates(market_data.calendar.trade_dates, end_date=end_date)),
        universe_info=_truncate_universe_info(market_data.universe_info, symbols=symbols),
        benchmark=_truncate_benchmark(market_data.benchmark, end_date=end_date),
        corporate_actions=_truncate_corporate_actions(
            market_data.corporate_actions,
            end_date=end_date,
            symbols=symbols,
        ),
    )


def _truncate_price_frames(
    frames: Mapping[str, Any],
    *,
    end_date: str,
    symbols: Sequence[str] | None = None,
    cache: _MarketDataTruncationCache | None = None,
) -> dict[str, Any]:
    truncated: dict[str, Any] = {}
    end = pd.Timestamp(end_date)
    symbol_filter = _symbol_filter(symbols)
    for symbol in sorted(frames, key=str.casefold):
        if symbol_filter is not None and str(symbol) not in symbol_filter:
            continue
        frame = frames[symbol]
        if not isinstance(frame, pd.DataFrame) or "trade_date" not in frame.columns:
            truncated[symbol] = frame
            continue
        dates, normalized = _normalized_price_frame_for_truncation(frame, cache=cache)
        end_position = int(dates.searchsorted(end, side="right"))
        truncated[symbol] = normalized.iloc[:end_position]
    return truncated


def _normalized_price_frame_for_truncation(
    frame: pd.DataFrame,
    *,
    cache: _MarketDataTruncationCache | None,
) -> tuple[pd.DatetimeIndex, pd.DataFrame]:
    cache_key = (id(frame), len(frame))
    if cache is not None:
        cached = cache.price_frames.get(cache_key)
        if cached is not None:
            return cached

    dates = frame["trade_date"]
    normalized = frame
    if not is_datetime64_any_dtype(dates):
        normalized = frame.copy()
        normalized["trade_date"] = pd.to_datetime(normalized["trade_date"], errors="raise")
        dates = normalized["trade_date"]
    if not dates.is_monotonic_increasing:
        normalized = normalized.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
        dates = normalized["trade_date"]
    elif normalized.index.has_duplicates or not normalized.index.equals(pd.RangeIndex(len(normalized))):
        normalized = normalized.reset_index(drop=True)
        dates = normalized["trade_date"]

    out = (pd.DatetimeIndex(dates), normalized)
    if cache is not None:
        cache.price_frames[cache_key] = out
    return out


def _truncate_trade_dates(trade_dates: Sequence[str], *, end_date: str) -> tuple[str, ...]:
    end = pd.Timestamp(end_date)
    dates = pd.to_datetime(list(trade_dates), errors="raise")
    return tuple(pd.Timestamp(value).strftime("%Y-%m-%d") for value in sorted(dates[dates <= end]))


def _truncate_universe_info(
    universe_info: UniverseInfo | None,
    *,
    symbols: Sequence[str] | None = None,
) -> UniverseInfo | None:
    symbol_filter = _symbol_filter(symbols)
    if universe_info is None:
        return None
    resolved_symbols = (
        tuple(symbol for symbol in universe_info.symbols if symbol in symbol_filter)
        if symbol_filter is not None
        else tuple(universe_info.symbols)
    )
    return UniverseInfo(
        symbols=tuple(sorted(resolved_symbols, key=str.casefold)),
        metadata=universe_info.metadata,
    )


def _truncate_benchmark(benchmark: BenchmarkSeries | None, *, end_date: str) -> BenchmarkSeries | None:
    if benchmark is None or benchmark.values is None:
        return benchmark
    values = benchmark.values
    if not isinstance(values, pd.DataFrame) or "trade_date" not in values.columns:
        return benchmark
    normalized = values.copy()
    normalized["trade_date"] = pd.to_datetime(normalized["trade_date"], errors="raise")
    normalized = normalized.loc[normalized["trade_date"] <= pd.Timestamp(end_date)]
    return BenchmarkSeries(values=normalized.sort_values("trade_date", kind="mergesort").reset_index(drop=True))


def _truncate_corporate_actions(
    corporate_actions: CorporateActions | None,
    *,
    end_date: str,
    symbols: Sequence[str] | None = None,
) -> CorporateActions | None:
    if corporate_actions is None:
        return None
    events: dict[str, Any] = {}
    symbol_filter = _symbol_filter(symbols)
    for key in sorted(corporate_actions.events, key=str.casefold):
        value = corporate_actions.events[key]
        if isinstance(value, pd.DataFrame) and (date_column := _event_date_column(value)) is not None:
            normalized = _truncate_event_frame(value, end_date=end_date, date_column=date_column)
            normalized = _filter_symbol_frame(normalized, symbol_filter=symbol_filter)
            events[key] = normalized.sort_values(date_column, kind="mergesort").reset_index(drop=True)
        elif isinstance(value, pd.DataFrame):
            events[key] = _filter_symbol_frame(value.copy(), symbol_filter=symbol_filter).reset_index(drop=True)
        else:
            events[key] = value
    return CorporateActions(events=events)


def _event_date_column(frame: pd.DataFrame) -> str | None:
    for column in ("trade_date", "effective_date"):
        if column in frame.columns:
            return column
    return None


def _truncate_event_frame(frame: pd.DataFrame, *, end_date: str, date_column: str) -> pd.DataFrame:
    normalized = frame.copy()
    normalized[date_column] = pd.to_datetime(normalized[date_column], errors="raise")
    return normalized.loc[normalized[date_column] <= pd.Timestamp(end_date)]


def _symbol_filter(symbols: Sequence[str] | None) -> frozenset[str] | None:
    if symbols is None:
        return None
    return frozenset(str(symbol) for symbol in symbols if str(symbol).strip())


def _filter_symbol_frame(frame: pd.DataFrame, *, symbol_filter: frozenset[str] | None) -> pd.DataFrame:
    if symbol_filter is None:
        return frame
    for column in ("symbol", "stock_code"):
        if column in frame.columns:
            return frame.loc[frame[column].astype(str).isin(symbol_filter)].copy()
    return frame


def _latest_snapshot(ledger: Sequence[DailyLedgerSnapshot]) -> DailyLedgerSnapshot | None:
    if not ledger:
        return None
    return sorted(ledger, key=lambda item: item.trade_date)[-1]


def _pending_buckets_from_snapshot(snapshot: DailyLedgerSnapshot | None) -> tuple[PendingCashBucket, ...]:
    if snapshot is None or snapshot.pending_proceeds <= 0:
        return ()
    return (
        PendingCashBucket(
            release_date=snapshot.trade_date,
            amount=float(snapshot.pending_proceeds),
        ),
    )


def _snapshot_metadata(snapshot: DailyLedgerSnapshot | None) -> dict[str, object]:
    if snapshot is None:
        return {"context_has_ledger_snapshot": False}
    return {
        "context_has_ledger_snapshot": True,
        "context_ledger_trade_date": snapshot.trade_date,
        "context_ledger_cash": float(snapshot.cash),
        "context_ledger_equity": float(snapshot.equity),
        "context_ledger_available_cash": float(snapshot.available_cash),
        "context_ledger_pending_proceeds": float(snapshot.pending_proceeds),
        "context_ledger_buying_power": float(snapshot.buying_power),
        "context_ledger_margin_loan": float(snapshot.margin_loan),
        "context_ledger_margin_headroom": float(snapshot.margin_headroom),
    }


def _ledger_curve_metadata(
    ledger: Sequence[DailyLedgerSnapshot],
    *,
    snapshot: DailyLedgerSnapshot | None,
) -> dict[str, object]:
    if snapshot is None:
        return {
            "context_peak_equity": None,
            "context_drawdown_pct": 0.0,
        }
    peak_equity = max((float(row.equity) for row in ledger), default=float(snapshot.equity))
    peak_equity = max(float(peak_equity), float(snapshot.equity))
    if peak_equity <= 0:
        drawdown_pct = 0.0
    else:
        drawdown_pct = max(0.0, (peak_equity - float(snapshot.equity)) / peak_equity)
    return {
        "context_peak_equity": float(peak_equity),
        "context_drawdown_pct": float(drawdown_pct),
    }


def _intent_sort_key(intent: IntentLike) -> tuple[str, str, str, float]:
    side = getattr(intent, "side", None)
    return (
        str(getattr(intent, "trade_date", "")),
        str(getattr(intent, "symbol", "")),
        str(getattr(side, "value", side) or ""),
        -float(getattr(intent, "score", 0.0) or 0.0),
    )


__all__ = ["run_backtest_v2_interleaved"]
