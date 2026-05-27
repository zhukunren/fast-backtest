"""Long-short next-open execution simulator for Engine V2."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

from engine_v2.accounting.valuation import ClosePriceValuation
from engine_v2.core.errors import InvalidEngineRequestError
from engine_v2.domain.cashflow import PendingCashBucket
from engine_v2.domain.enums import ExecutionSide, ExecutionTiming, OrderType
from engine_v2.domain.fills import Fill
from engine_v2.domain.orders import Order
from engine_v2.domain.positions import PositionLot

from .borrow import resolve_short_borrow_rate_tiers
from .margin import effective_max_margin_loan
from .protocols import ExecutionResult
from .attempt_decisions import (
    build_long_short_borrow_rate_metadata,
    build_long_short_fill_metadata,
    decide_long_short_attempt_quantity,
)
from .fill_state_transitions import apply_long_short_fill_transition
from .simulator import (
    LongOnlyNextOpenExecutionPolicy,
    _resolve_calendar_trade_dates,
)
from .fill_rejections import LongShortFillRejectionMixin
from .long_short_borrow_locate import LongShortBorrowLocateMixin
from .long_short_maintenance_closeout import LongShortMaintenanceCloseoutMixin
from .run_end_orchestration import finalize_long_short_run_end
from .terminal_rejections import (
    prepare_next_bar_attempt_context,
    reject_long_short_non_fill_attempt,
    reject_long_short_unfilled_residual,
    reject_missing_next_bar_attempt,
    reject_preflight_attempt,
)


@dataclass(slots=True)
class LongShortNextOpenExecutionPolicy(
    LongShortFillRejectionMixin,
    LongShortMaintenanceCloseoutMixin,
    LongShortBorrowLocateMixin,
    LongOnlyNextOpenExecutionPolicy,
):
    """Fill long and short orders on the next available bar open."""

    close_col: str = "close"
    short_borrow_daily_rate: float | None = None
    short_borrow_available_col: str | None = "short_borrow_available"
    short_locate_available_col: str | None = "short_locate_available"
    borrow_valuation: ClosePriceValuation = field(init=False)

    def __post_init__(self) -> None:
        LongOnlyNextOpenExecutionPolicy.__post_init__(self)
        if self.short_borrow_daily_rate is not None and self.short_borrow_daily_rate < 0:
            raise InvalidEngineRequestError(
                "LongShortNextOpenExecutionPolicy.short_borrow_daily_rate must be non-negative."
            )
        if self.short_borrow_available_col is not None and not self.short_borrow_available_col.strip():
            raise InvalidEngineRequestError(
                "LongShortNextOpenExecutionPolicy.short_borrow_available_col must be non-empty when provided."
            )
        if self.short_locate_available_col is not None and not self.short_locate_available_col.strip():
            raise InvalidEngineRequestError(
                "LongShortNextOpenExecutionPolicy.short_locate_available_col must be non-empty when provided."
            )
        self.borrow_valuation = ClosePriceValuation(close_col=self.close_col)

    def simulate(
        self,
        *,
        orders: Sequence[Order],
        market_data,
        run_spec,
    ) -> ExecutionResult:
        if run_spec.execution_timing is not ExecutionTiming.NEXT_OPEN:
            raise InvalidEngineRequestError(
                "LongShortNextOpenExecutionPolicy only supports execution_timing=NEXT_OPEN."
            )
        self._price_frame_cache.clear()
        self.borrow_valuation.clear_cache()

        simulation_inputs = self._prepare_simulation_inputs(orders=orders)
        fills: list[Fill] = []
        events = list(simulation_inputs.initial_events)
        rejections = list(simulation_inputs.initial_rejections)
        prepared_orders = simulation_inputs.prepared_orders
        selected_interactions = simulation_inputs.selected_interactions
        order_by_id = simulation_inputs.order_by_id
        control_actions = simulation_inputs.control_actions
        modify_actions_by_target = simulation_inputs.modify_actions_by_target
        executable_orders = simulation_inputs.executable_orders
        free_cash = float(run_spec.initial_cash)
        held_short_proceeds = 0.0
        pending_proceeds: tuple[PendingCashBucket, ...] = ()
        intraday_credit_used = 0.0
        margin_loan = 0.0
        open_long_positions: dict[str, float] = {}
        open_short_lots: dict[str, tuple[PositionLot, ...]] = {}
        calendar_trade_dates = _resolve_calendar_trade_dates(market_data=market_data)
        settlement_lag = self._resolve_settlement_lag(run_spec=run_spec)
        max_margin_loan = effective_max_margin_loan(
            max_margin_loan=self._resolve_max_margin_loan(run_spec=run_spec),
            margin_buffer_ratio=self._resolve_margin_buffer_ratio(run_spec=run_spec),
        )
        margin_interest_daily_rate = self._resolve_margin_interest_daily_rate(run_spec=run_spec)
        intraday_credit_limit = self._resolve_intraday_credit_limit(run_spec=run_spec)
        long_maintenance_margin_ratio = self._resolve_long_maintenance_margin_ratio(run_spec=run_spec)
        short_maintenance_margin_ratio = self._resolve_short_maintenance_margin_ratio(run_spec=run_spec)
        house_maintenance_margin_buffer_ratio = self._resolve_house_maintenance_margin_buffer_ratio(run_spec=run_spec)
        short_borrow_daily_rate = self._resolve_short_borrow_daily_rate(run_spec=run_spec)
        short_borrow_rate_tiers = resolve_short_borrow_rate_tiers(
            run_spec=run_spec,
            daily_rate_override=self.short_borrow_daily_rate,
        )
        run_trade_dates = tuple(
            trade_date
            for trade_date in calendar_trade_dates
            if run_spec.start_date <= trade_date <= run_spec.end_date
        )
        remaining_liquidity_by_bar: dict[tuple[str, str, str], float] = {}
        remaining_borrow_by_bar: dict[tuple[str, str], float] = {}
        runtime_state = self._initialize_attempt_runtime_state(executable_orders=executable_orders)

        for attempt in self._resolve_order_attempts(
            orders=prepared_orders,
            market_data=market_data,
            selected_interactions=selected_interactions,
        ):
            prepared_attempt = self._prepare_execution_attempt(
                attempt=attempt,
                control_actions=control_actions,
                runtime_state=runtime_state,
            )
            if prepared_attempt is None:
                continue
            original_order = prepared_attempt.original_order
            order = prepared_attempt.order
            control_action = prepared_attempt.control_action
            attempt_metadata = prepared_attempt.attempt_metadata
            if original_order.side not in {
                ExecutionSide.BUY,
                ExecutionSide.SELL,
                ExecutionSide.SHORT_SELL,
                ExecutionSide.BUY_TO_COVER,
            }:
                raise InvalidEngineRequestError(
                    "LongShortNextOpenExecutionPolicy only supports BUY/SELL/SHORT_SELL/BUY_TO_COVER orders."
                )

            if attempt.execution_date is not None and attempt.execution_date != runtime_state.active_execution_date:
                (
                    free_cash,
                    pending_proceeds,
                    intraday_credit_used,
                    margin_loan,
                    open_short_lots,
                ) = self._roll_cash_state_to_execution_date(
                    free_cash=free_cash,
                    pending_proceeds=pending_proceeds,
                    intraday_credit_used=intraday_credit_used,
                    margin_loan=margin_loan,
                    max_margin_loan=max_margin_loan,
                    open_short_lots=open_short_lots,
                    from_date=runtime_state.active_execution_date,
                    to_date=attempt.execution_date,
                    trade_dates=calendar_trade_dates,
                    market_data=market_data,
                    margin_interest_daily_rate=margin_interest_daily_rate,
                    short_borrow_daily_rate=short_borrow_daily_rate,
                )
                runtime_state.active_execution_date = attempt.execution_date
                (
                    free_cash,
                    held_short_proceeds,
                    pending_proceeds,
                    open_long_positions,
                    open_short_lots,
                    intraday_credit_used,
                    margin_loan,
                    locate_closeout_fills,
                    locate_closeout_rejections,
                    remaining_liquidity_by_bar,
                ) = self._apply_forced_locate_closeouts_for_date(
                    trade_date=attempt.execution_date,
                    market_data=market_data,
                    free_cash=free_cash,
                    held_short_proceeds=held_short_proceeds,
                    pending_proceeds=pending_proceeds,
                    open_long_positions=open_long_positions,
                    open_short_lots=open_short_lots,
                    intraday_credit_used=intraday_credit_used,
                    intraday_credit_limit=intraday_credit_limit,
                    margin_loan=margin_loan,
                    max_margin_loan=max_margin_loan,
                    trade_dates=calendar_trade_dates,
                    settlement_lag=settlement_lag,
                    remaining_liquidity_by_bar=remaining_liquidity_by_bar,
                )
                fills.extend(locate_closeout_fills)
                rejections.extend(locate_closeout_rejections)
                (
                    free_cash,
                    held_short_proceeds,
                    pending_proceeds,
                    open_long_positions,
                    open_short_lots,
                    intraday_credit_used,
                    margin_loan,
                    forced_liquidation_fills,
                    forced_liquidation_rejections,
                    remaining_liquidity_by_bar,
                ) = self._apply_forced_maintenance_liquidations_for_date(
                    trade_date=attempt.execution_date,
                    market_data=market_data,
                    free_cash=free_cash,
                    held_short_proceeds=held_short_proceeds,
                    pending_proceeds=pending_proceeds,
                    open_long_positions=open_long_positions,
                    open_short_lots=open_short_lots,
                    intraday_credit_used=intraday_credit_used,
                    intraday_credit_limit=intraday_credit_limit,
                    margin_loan=margin_loan,
                    max_margin_loan=max_margin_loan,
                    trade_dates=calendar_trade_dates,
                    settlement_lag=settlement_lag,
                    long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                    short_maintenance_margin_ratio=short_maintenance_margin_ratio,
                    house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
                    remaining_liquidity_by_bar=remaining_liquidity_by_bar,
                )
                fills.extend(forced_liquidation_fills)
                rejections.extend(forced_liquidation_rejections)

            next_bar = attempt.next_bar
            if reject_missing_next_bar_attempt(
                policy=self,
                original_order=original_order,
                order=order,
                attempt=attempt,
                attempt_metadata=attempt_metadata,
                runtime_state=runtime_state,
                rejections=rejections,
            ):
                continue
            context = prepare_next_bar_attempt_context(
                policy=self,
                order=order,
                attempt=attempt,
                attempt_metadata=attempt_metadata,
                remaining_liquidity_by_bar=remaining_liquidity_by_bar,
            )
            next_bar = context.next_bar
            liquidity_key = context.liquidity_key
            remaining_liquidity_before = context.remaining_liquidity_before
            if reject_preflight_attempt(
                policy=self,
                original_order=original_order,
                order=order,
                attempt=attempt,
                control_action=control_action,
                attempt_metadata=attempt_metadata,
                runtime_state=runtime_state,
                rejections=rejections,
                context=context,
            ):
                continue

            decision = decide_long_short_attempt_quantity(
                policy=self,
                order=order,
                next_bar=next_bar,
                market_data=market_data,
                remaining_liquidity_before=remaining_liquidity_before,
                liquidity_key=liquidity_key,
                remaining_borrow_by_bar=remaining_borrow_by_bar,
                free_cash=free_cash,
                held_short_proceeds=held_short_proceeds,
                pending_proceeds=pending_proceeds,
                open_long_positions=open_long_positions,
                open_short_lots=open_short_lots,
                intraday_credit_used=intraday_credit_used,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=margin_loan,
                max_margin_loan=max_margin_loan,
                calendar_trade_dates=calendar_trade_dates,
                settlement_lag=settlement_lag,
                long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                short_maintenance_margin_ratio=short_maintenance_margin_ratio,
                house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
            )
            fill_quantity = decision.fill_quantity
            if reject_long_short_non_fill_attempt(
                policy=self,
                original_order=original_order,
                order=order,
                attempt=attempt,
                control_action=control_action,
                attempt_metadata=attempt_metadata,
                runtime_state=runtime_state,
                rejections=rejections,
                next_bar=next_bar,
                decision=decision,
                house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
            ):
                continue

            priced_execution = self._price_execution_from_depth(
                symbol=order.symbol,
                side=order.side,
                bar=next_bar,
                requested_quantity=fill_quantity,
                remaining_liquidity=remaining_liquidity_before,
                limit_price=order.limit_price if order.order_type is OrderType.LIMIT else None,
            )
            borrow_rate_metadata = build_long_short_borrow_rate_metadata(
                order=order,
                fill_quantity=fill_quantity,
                open_short_lots=open_short_lots,
                short_borrow_rate_tiers=short_borrow_rate_tiers,
                short_borrow_daily_rate=short_borrow_daily_rate,
            )
            fill_metadata = build_long_short_fill_metadata(
                attempt_metadata=attempt_metadata,
                order=order,
                run_execution_timing=run_spec.execution_timing,
                decision=decision,
                priced_execution=priced_execution,
                remaining_liquidity_before=remaining_liquidity_before,
                liquidity_pool=self._liquidity_pool_name(side=order.side, bar=next_bar),
                open_long_positions=open_long_positions,
                open_short_lots=open_short_lots,
                borrow_rate_metadata=borrow_rate_metadata,
                short_borrow_daily_rate=short_borrow_daily_rate,
                house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
            )
            transition = apply_long_short_fill_transition(
                policy=self,
                runtime_state=runtime_state,
                original_order=original_order,
                order=order,
                attempt=attempt,
                next_bar=next_bar,
                market_data=market_data,
                priced_execution=priced_execution,
                fill_quantity=fill_quantity,
                fill_metadata=fill_metadata,
                free_cash=free_cash,
                held_short_proceeds=held_short_proceeds,
                pending_proceeds=pending_proceeds,
                open_long_positions=open_long_positions,
                open_short_lots=open_short_lots,
                intraday_credit_used=intraday_credit_used,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=margin_loan,
                max_margin_loan=max_margin_loan,
                calendar_trade_dates=calendar_trade_dates,
                settlement_lag=settlement_lag,
                remaining_liquidity_before=remaining_liquidity_before,
                liquidity_key=liquidity_key,
                remaining_liquidity_by_bar=remaining_liquidity_by_bar,
                borrow_capacity_before=decision.borrow_capacity_before,
                remaining_borrow_by_bar=remaining_borrow_by_bar,
                long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                short_maintenance_margin_ratio=short_maintenance_margin_ratio,
                house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
            )
            free_cash = transition.free_cash
            held_short_proceeds = transition.held_short_proceeds
            pending_proceeds = transition.pending_proceeds
            open_long_positions = transition.open_long_positions
            open_short_lots = transition.open_short_lots
            intraday_credit_used = transition.intraday_credit_used
            margin_loan = transition.margin_loan
            fills.append(transition.fill)
            lineage_filled_quantity_after = transition.lineage_filled_quantity_after
            lineage_remaining_quantity_after = transition.lineage_remaining_quantity_after
            if reject_long_short_unfilled_residual(
                policy=self,
                original_order=original_order,
                order=order,
                attempt=attempt,
                control_action=control_action,
                attempt_metadata=attempt_metadata,
                runtime_state=runtime_state,
                rejections=rejections,
                next_bar=next_bar,
                fill_quantity=fill_quantity,
                decision=decision,
                lineage_filled_quantity_after=lineage_filled_quantity_after,
                lineage_remaining_quantity_after=lineage_remaining_quantity_after,
                house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
            ):
                continue

        finalize_long_short_run_end(
            policy=self,
            runtime_state=runtime_state,
            run_trade_dates=run_trade_dates,
            calendar_trade_dates=calendar_trade_dates,
            market_data=market_data,
            free_cash=free_cash,
            held_short_proceeds=held_short_proceeds,
            pending_proceeds=pending_proceeds,
            open_long_positions=open_long_positions,
            open_short_lots=open_short_lots,
            intraday_credit_used=intraday_credit_used,
            intraday_credit_limit=intraday_credit_limit,
            margin_loan=margin_loan,
            max_margin_loan=max_margin_loan,
            margin_interest_daily_rate=margin_interest_daily_rate,
            short_borrow_daily_rate=short_borrow_daily_rate,
            settlement_lag=settlement_lag,
            long_maintenance_margin_ratio=long_maintenance_margin_ratio,
            short_maintenance_margin_ratio=short_maintenance_margin_ratio,
            house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
            remaining_liquidity_by_bar=remaining_liquidity_by_bar,
            fills=fills,
            rejections=rejections,
        )
        self._finalize_pending_control_actions(
            executable_orders=executable_orders,
            control_actions=control_actions,
            modify_actions_by_target=modify_actions_by_target,
            runtime_state=runtime_state,
            order_by_id=order_by_id,
            events=events,
            rejections=rejections,
        )
        return ExecutionResult(
            fills=tuple(fills),
            events=tuple(sorted(events, key=self._order_event_sort_key)),
            rejections=tuple(rejections),
        )





__all__ = ["LongShortNextOpenExecutionPolicy"]
