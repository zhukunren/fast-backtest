"""Long-short next-open execution simulator for Engine V2."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

from engine_v2.accounting.valuation import ClosePriceValuation
from engine_v2.api.errors import InvalidEngineRequestError
from engine_v2.domain.cashflow import PendingCashBucket
from engine_v2.domain.enums import ExecutionSide, ExecutionTiming, OrderType, TimeInForce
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
            if next_bar is None:
                rejections.append(
                    self._build_attempt_rejection(
                        order=order,
                        attempt=attempt,
                        reason_code="no_next_bar",
                        message="No tradable next bar was available after the signal date.",
                        metadata=attempt_metadata,
                    )
                )
                runtime_state.remaining_quantity_by_order[original_order.order_id] = 0.0
                continue

            liquidity_key = self._liquidity_key(
                symbol=order.symbol,
                trade_date=str(next_bar["trade_date"]),
                side=order.side,
                bar=next_bar,
            )
            remaining_liquidity_before = remaining_liquidity_by_bar.get(
                liquidity_key,
                self._bar_liquidity_capacity(side=order.side, bar=next_bar),
            )
            reference_price, reference_price_source = self._current_reference_price(
                symbol=order.symbol,
                side=order.side,
                bar=next_bar,
                remaining_liquidity=remaining_liquidity_before,
            )
            attempt_metadata["reference_price"] = reference_price
            attempt_metadata["reference_price_source"] = reference_price_source
            attempt_metadata["next_bar_trade_date"] = str(next_bar["trade_date"])
            if order.order_type is OrderType.LIMIT and not self._limit_order_is_marketable(
                side=order.side,
                limit_price=order.limit_price,
                reference_price=reference_price,
            ):
                if order.tif is TimeInForce.GTC and (not attempt.is_final_attempt or control_action is not None):
                    continue
                limit_metadata = dict(attempt_metadata)
                limit_metadata["observed_price"] = reference_price
                if order.tif is TimeInForce.GTC:
                    rejections.append(
                        self._build_gtc_expired_rejection(
                            order=order,
                            attempt=attempt,
                            message="Limit order did not become marketable before the run ended.",
                            last_reason_code="limit_not_reached",
                            metadata=limit_metadata,
                        )
                    )
                else:
                    rejections.append(
                        self._build_attempt_rejection(
                            order=order,
                            attempt=attempt,
                            reason_code=self._limit_expiration_reason_code(order=order),
                            message=self._limit_expiration_message(order=order),
                            metadata=limit_metadata,
                        )
                    )
                runtime_state.remaining_quantity_by_order[original_order.order_id] = 0.0
                continue

            rejection_reason = self.tradability_guard.rejection_reason(side=order.side, bar=next_bar)
            if rejection_reason:
                rejection_metadata = dict(attempt_metadata)
                rejection_metadata["blocking_reason_code"] = rejection_reason
                if order.tif is TimeInForce.GTC and (not attempt.is_final_attempt or control_action is not None):
                    continue
                if order.tif is TimeInForce.GTC:
                    rejections.append(
                        self._build_gtc_expired_rejection(
                            order=order,
                            attempt=attempt,
                            message="Limit order expired while the execution bar remained untradable.",
                            last_reason_code=rejection_reason,
                            metadata=rejection_metadata,
                        )
                    )
                else:
                    rejections.append(
                        self._build_attempt_rejection(
                            order=order,
                            attempt=attempt,
                            reason_code=rejection_reason,
                            message=f"Order was rejected by tradability guard: {rejection_reason}.",
                            metadata=rejection_metadata,
                        )
                    )
                runtime_state.remaining_quantity_by_order[original_order.order_id] = 0.0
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
            max_liquidity_qty = decision.max_liquidity_qty
            max_cash_qty = decision.max_cash_qty
            max_position_qty = decision.max_position_qty
            max_borrow_qty = decision.max_borrow_qty
            max_locate_qty = decision.max_locate_qty
            max_maintenance_qty = decision.max_maintenance_qty
            free_cash_before = decision.free_cash_before
            held_short_proceeds_before = decision.held_short_proceeds_before
            pending_proceeds_before = decision.pending_proceeds_before
            intraday_credit_used_before = decision.intraday_credit_used_before
            intraday_credit_headroom_before = decision.intraday_credit_headroom_before
            margin_loan_before = decision.margin_loan_before
            margin_headroom_before = decision.margin_headroom_before
            buying_power_before = decision.buying_power_before
            covering_power_before = decision.covering_power_before
            borrow_capacity_before = decision.borrow_capacity_before
            locate_capacity_before = decision.locate_capacity_before
            maintenance_requirement_before = decision.maintenance_requirement_before
            maintenance_excess_before = decision.maintenance_excess_before
            maintenance_target_excess_before = decision.maintenance_target_excess_before
            if order.tif is TimeInForce.FOK and fill_quantity + 1e-9 < float(order.quantity):
                blocker_rejection = (
                    self._zero_fill_rejection(
                        order=order,
                        next_bar=next_bar,
                        max_liquidity_qty=max_liquidity_qty,
                        max_cash_qty=max_cash_qty,
                        max_position_qty=max_position_qty,
                        free_cash=free_cash_before,
                        held_short_proceeds=held_short_proceeds_before,
                        pending_proceeds=pending_proceeds_before,
                        intraday_credit_used=intraday_credit_used_before,
                        intraday_credit_headroom=intraday_credit_headroom_before,
                        margin_loan=margin_loan_before,
                        margin_headroom=margin_headroom_before,
                        buying_power=buying_power_before,
                        covering_power=covering_power_before,
                        borrow_capacity=borrow_capacity_before,
                        locate_capacity=locate_capacity_before,
                        maintenance_requirement=maintenance_requirement_before,
                        maintenance_excess=maintenance_excess_before,
                        maintenance_target_excess=maintenance_target_excess_before,
                        max_maintenance_qty=max_maintenance_qty,
                        house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
                    )
                    if fill_quantity <= 0
                    else self._partial_fill_rejection(
                        order=order,
                        next_bar=next_bar,
                        filled_quantity=fill_quantity,
                        max_liquidity_qty=max_liquidity_qty,
                        max_cash_qty=max_cash_qty,
                        max_position_qty=max_position_qty,
                        max_borrow_qty=max_borrow_qty,
                        max_locate_qty=max_locate_qty,
                        max_maintenance_qty=max_maintenance_qty,
                        house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
                        maintenance_target_excess=maintenance_target_excess_before,
                    )
                )
                fok_metadata = dict(blocker_rejection.metadata)
                fok_metadata.update(attempt_metadata)
                rejections.append(
                    self._build_fok_rejection(
                        order=order,
                        message="Fill-or-kill order could not be fully executed on the next execution bar.",
                        max_fillable_quantity=fill_quantity,
                        metadata=fok_metadata,
                    )
                )
                runtime_state.remaining_quantity_by_order[original_order.order_id] = 0.0
                continue
            if fill_quantity <= 0:
                zero_fill_rejection = self._zero_fill_rejection(
                    order=order,
                    next_bar=next_bar,
                    max_liquidity_qty=max_liquidity_qty,
                    max_cash_qty=max_cash_qty,
                    max_position_qty=max_position_qty,
                    free_cash=free_cash_before,
                    held_short_proceeds=held_short_proceeds_before,
                    pending_proceeds=pending_proceeds_before,
                    intraday_credit_used=intraday_credit_used_before,
                    intraday_credit_headroom=intraday_credit_headroom_before,
                    margin_loan=margin_loan_before,
                    margin_headroom=margin_headroom_before,
                    buying_power=buying_power_before,
                    covering_power=covering_power_before,
                    borrow_capacity=borrow_capacity_before,
                    locate_capacity=locate_capacity_before,
                    maintenance_requirement=maintenance_requirement_before,
                    maintenance_excess=maintenance_excess_before,
                    maintenance_target_excess=maintenance_target_excess_before,
                    max_maintenance_qty=max_maintenance_qty,
                    house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
                )
                if order.tif is TimeInForce.GTC and (not attempt.is_final_attempt or control_action is not None):
                    continue
                if order.tif is TimeInForce.GTC:
                    zero_metadata = dict(zero_fill_rejection.metadata)
                    zero_metadata.update(attempt_metadata)
                    rejections.append(
                        self._build_gtc_expired_rejection(
                            order=order,
                            attempt=attempt,
                            message="Limit order expired without any executable quantity before the run ended.",
                            last_reason_code=zero_fill_rejection.reason_code,
                            metadata=zero_metadata,
                        )
                    )
                else:
                    rejections.append(zero_fill_rejection)
                runtime_state.remaining_quantity_by_order[original_order.order_id] = 0.0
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
                borrow_capacity_before=borrow_capacity_before,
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
            remaining_quantity_after = float(lineage_remaining_quantity_after)
            runtime_state.remaining_quantity_by_order[original_order.order_id] = remaining_quantity_after
            if remaining_quantity_after > 1e-9:
                if order.tif is TimeInForce.GTC and (not attempt.is_final_attempt or control_action is not None):
                    continue
                if order.tif is TimeInForce.GTC:
                    partial_rejection = self._partial_fill_rejection(
                        order=order,
                        next_bar=next_bar,
                        filled_quantity=fill_quantity,
                        max_liquidity_qty=max_liquidity_qty,
                        max_cash_qty=max_cash_qty,
                        max_position_qty=max_position_qty,
                        max_borrow_qty=max_borrow_qty,
                        max_locate_qty=max_locate_qty,
                        max_maintenance_qty=max_maintenance_qty,
                        house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
                        maintenance_target_excess=maintenance_target_excess_before,
                    )
                    partial_metadata = dict(partial_rejection.metadata)
                    partial_metadata.update(attempt_metadata)
                    partial_metadata["filled_quantity_total"] = float(lineage_filled_quantity_after)
                    partial_metadata["remaining_order_quantity"] = float(lineage_remaining_quantity_after)
                    partial_metadata["lineage_filled_quantity_after"] = float(lineage_filled_quantity_after)
                    partial_metadata["lineage_remaining_quantity_after"] = float(lineage_remaining_quantity_after)
                    rejections.append(
                        self._build_gtc_expired_rejection(
                            order=order,
                            attempt=attempt,
                            message="Limit order expired with unfilled residual quantity before the run ended.",
                            last_reason_code=partial_rejection.reason_code,
                            metadata=partial_metadata,
                        )
                    )
                else:
                    rejections.append(
                        self._partial_fill_rejection(
                            order=order,
                            next_bar=next_bar,
                            filled_quantity=fill_quantity,
                            max_liquidity_qty=max_liquidity_qty,
                            max_cash_qty=max_cash_qty,
                            max_position_qty=max_position_qty,
                            max_borrow_qty=max_borrow_qty,
                            max_locate_qty=max_locate_qty,
                            max_maintenance_qty=max_maintenance_qty,
                            house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
                            maintenance_target_excess=maintenance_target_excess_before,
                        )
                    )
                runtime_state.remaining_quantity_by_order[original_order.order_id] = 0.0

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
