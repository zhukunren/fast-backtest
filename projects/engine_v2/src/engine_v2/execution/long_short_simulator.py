"""Long-short next-open execution simulator for Engine V2."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Sequence

from engine_v2.accounting.lot_matcher import consume_short_lots, open_short_lot
from engine_v2.accounting.valuation import ClosePriceValuation
from engine_v2.api.errors import InvalidEngineRequestError
from engine_v2.domain.cashflow import PendingCashBucket, add_pending_cash, pending_cash_total
from engine_v2.domain.enums import ExecutionSide, ExecutionTiming, OrderType, TimeInForce
from engine_v2.domain.events import OrderEvent
from engine_v2.domain.fills import Fill
from engine_v2.domain.orders import Order
from engine_v2.domain.positions import PositionLot
from engine_v2.domain.rejections import OrderRejection

from .borrow import (
    allocate_short_borrow_rate_tiers,
    accrue_short_borrow_costs,
    apply_cover_against_short_collateral,
    apply_short_borrow_fee,
    resolve_short_borrow_capacity,
    resolve_short_borrow_daily_rate,
    resolve_short_borrow_rate_tiers,
    resolve_short_locate_capacity,
    total_covering_power,
)
from .fill_model import build_fill
from .margin import (
    accrue_margin_interest,
    apply_released_cash_with_credit_and_margin,
    close_intraday_credit_day,
    effective_max_margin_loan,
    maintenance_margin_excess,
    maintenance_margin_excess_threshold,
    maintenance_margin_is_satisfied,
    maintenance_margin_requirement,
    remaining_intraday_credit_headroom,
    remaining_margin_headroom,
    resolve_intraday_credit_limit,
    resolve_margin_buffer_ratio,
    resolve_margin_interest_daily_rate,
    resolve_max_margin_loan,
    settle_pending_cash_with_margin,
    spend_cash_with_credit_and_margin,
    total_buying_power,
)
from .protocols import ExecutionResult
from .rejections import build_execution_rejection
from .simulator import (
    LongOnlyNextOpenExecutionPolicy,
    _ForcedLiquidationCandidate,
    _ResolvedOrderAttempt,
    _resolve_calendar_trade_dates,
    _resolve_cash_settlement_date,
    _trade_dates_after,
)


@dataclass(slots=True)
class LongShortNextOpenExecutionPolicy(LongOnlyNextOpenExecutionPolicy):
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

        fills: list[Fill] = []
        events: list[OrderEvent] = []
        rejections = []
        prepared_orders = self._prepare_orders_for_execution(orders=orders)
        selected_interactions = self._select_order_interactions(orders=prepared_orders)
        order_by_id = {order.order_id: order for order in prepared_orders}
        control_actions = selected_interactions.control_actions
        modify_actions_by_target = selected_interactions.modify_actions_by_target
        events.extend(
            self._build_modify_ack_events(
                orders=prepared_orders,
                modify_actions_by_target=modify_actions_by_target,
            )
        )
        rejections.extend(selected_interactions.control_rejections)
        executable_orders = tuple(
            order
            for order in prepared_orders
            if self._is_executable_order(
                order=order,
                executable_order_ids=selected_interactions.executable_order_ids,
            )
        )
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
        active_execution_date: str | None = None
        remaining_quantity_by_order = {order.order_id: float(order.quantity) for order in executable_orders}
        filled_quantity_by_order_id = {order.order_id: 0.0 for order in executable_orders}
        last_modify_action_by_order: dict[str, str] = {}

        for attempt in self._resolve_order_attempts(
            orders=prepared_orders,
            market_data=market_data,
            selected_interactions=selected_interactions,
        ):
            original_order = attempt.order
            control_action = control_actions.get(original_order.order_id)
            active_modify_action_order_id = (
                str(original_order.metadata.get("active_modify_action_order_id"))
                if original_order.metadata and original_order.metadata.get("active_modify_action_order_id") is not None
                else None
            )
            if active_modify_action_order_id is not None:
                if last_modify_action_by_order.get(original_order.order_id) != active_modify_action_order_id:
                    remaining_quantity_by_order[original_order.order_id] = self._lineage_remaining_quantity(
                        order=original_order,
                        filled_quantity_by_order_id=filled_quantity_by_order_id,
                    )
                    last_modify_action_by_order[original_order.order_id] = active_modify_action_order_id
            lineage_filled_quantity_before = self._lineage_filled_quantity_total(
                order=original_order,
                filled_quantity_by_order_id=filled_quantity_by_order_id,
            )
            remaining_quantity = min(
                float(remaining_quantity_by_order.get(original_order.order_id, original_order.quantity)),
                max(0.0, float(original_order.quantity - lineage_filled_quantity_before)),
            )
            if remaining_quantity <= 0:
                continue
            order = self._build_attempt_order(order=original_order, quantity=remaining_quantity)
            if original_order.side not in {
                ExecutionSide.BUY,
                ExecutionSide.SELL,
                ExecutionSide.SHORT_SELL,
                ExecutionSide.BUY_TO_COVER,
            }:
                raise InvalidEngineRequestError(
                    "LongShortNextOpenExecutionPolicy only supports BUY/SELL/SHORT_SELL/BUY_TO_COVER orders."
                )
            attempt_metadata = self._build_order_attempt_metadata(
                order=original_order,
                attempt=attempt,
                attempt_quantity=remaining_quantity,
            )
            attempt_metadata["lineage_requested_quantity"] = float(original_order.quantity)
            attempt_metadata["lineage_filled_quantity_before"] = float(lineage_filled_quantity_before)
            attempt_metadata["lineage_remaining_quantity_before"] = float(remaining_quantity)

            if attempt.execution_date is not None and attempt.execution_date != active_execution_date:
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
                    from_date=active_execution_date,
                    to_date=attempt.execution_date,
                    trade_dates=calendar_trade_dates,
                    market_data=market_data,
                    margin_interest_daily_rate=margin_interest_daily_rate,
                    short_borrow_daily_rate=short_borrow_daily_rate,
                )
                active_execution_date = attempt.execution_date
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
                remaining_quantity_by_order[original_order.order_id] = 0.0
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
                remaining_quantity_by_order[original_order.order_id] = 0.0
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
                remaining_quantity_by_order[original_order.order_id] = 0.0
                continue

            total_cash_before = float(free_cash + held_short_proceeds)
            free_cash_before = float(free_cash)
            pending_proceeds_before = float(pending_cash_total(pending_proceeds))
            held_short_proceeds_before = float(held_short_proceeds)
            intraday_credit_used_before = float(intraday_credit_used)
            intraday_credit_headroom_before = remaining_intraday_credit_headroom(
                intraday_credit_limit=intraday_credit_limit,
                intraday_credit_used=intraday_credit_used_before,
            )
            margin_loan_before = float(margin_loan)
            margin_headroom_before = remaining_margin_headroom(
                max_margin_loan=max_margin_loan,
                margin_loan=margin_loan_before,
            )
            buying_power_before = total_buying_power(
                settled_cash=free_cash_before,
                buckets=pending_proceeds,
                intraday_credit_used=intraday_credit_used_before,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=margin_loan_before,
                max_margin_loan=max_margin_loan,
            )
            covering_power_before = total_covering_power(
                free_cash=free_cash_before,
                held_short_proceeds=held_short_proceeds_before,
                buckets=pending_proceeds,
                intraday_credit_used=intraday_credit_used_before,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=margin_loan_before,
                max_margin_loan=max_margin_loan,
            )
            maintenance_requirement_before, maintenance_excess_before = self._maintenance_margin_state(
                cash_balance=free_cash_before + held_short_proceeds_before,
                pending_proceeds=pending_proceeds,
                margin_loan=margin_loan_before,
                open_long_positions=open_long_positions,
                open_short_positions=self._short_positions_by_symbol(open_short_lots),
                trade_date=str(next_bar["trade_date"]),
                market_data=market_data,
                long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                short_maintenance_margin_ratio=short_maintenance_margin_ratio,
            )
            maintenance_target_excess_before = maintenance_margin_excess_threshold(
                maintenance_requirement=maintenance_requirement_before,
                buffer_ratio=house_maintenance_margin_buffer_ratio,
            )
            max_liquidity_qty = self._max_liquidity_quantity(
                side=order.side,
                bar=next_bar,
                requested_quantity=order.quantity,
                remaining_liquidity=remaining_liquidity_before,
                limit_price=order.limit_price if order.order_type is OrderType.LIMIT else None,
            )
            borrow_capacity_before = self._borrow_capacity_before_order(
                order=order,
                next_bar=next_bar,
                borrow_key=liquidity_key,
                remaining_borrow_by_bar=remaining_borrow_by_bar,
            )
            max_borrow_qty = float(order.quantity) if borrow_capacity_before == float("inf") else float(borrow_capacity_before)
            locate_capacity_before = self._locate_capacity_before_order(
                order=order,
                next_bar=next_bar,
                open_short_lots=open_short_lots,
            )
            max_locate_qty = float(order.quantity) if locate_capacity_before == float("inf") else float(locate_capacity_before)
            if order.side is ExecutionSide.BUY:
                max_cash_qty = self._max_affordable_quantity_from_depth(
                    side=order.side,
                    symbol=order.symbol,
                    bar=next_bar,
                    remaining_liquidity=remaining_liquidity_before,
                    buying_power=buying_power_before,
                    limit_price=order.limit_price if order.order_type is OrderType.LIMIT else None,
                )
            elif order.side is ExecutionSide.BUY_TO_COVER:
                max_cash_qty = self._max_affordable_quantity_from_depth(
                    side=order.side,
                    symbol=order.symbol,
                    bar=next_bar,
                    remaining_liquidity=remaining_liquidity_before,
                    buying_power=covering_power_before,
                    limit_price=order.limit_price if order.order_type is OrderType.LIMIT else None,
                )
            else:
                max_cash_qty = float(order.quantity)
            if order.side is ExecutionSide.SELL:
                max_position_qty = float(open_long_positions.get(order.symbol, 0.0))
            elif order.side is ExecutionSide.BUY_TO_COVER:
                max_position_qty = float(_short_position_quantity(open_short_lots.get(order.symbol, ())))
            else:
                max_position_qty = float(order.quantity)
            max_maintenance_qty = self._max_maintenance_quantity(
                order=order,
                execution_date=str(next_bar["trade_date"]),
                market_data=market_data,
                bar=next_bar,
                remaining_liquidity=remaining_liquidity_before,
                upper_bound=min(
                    float(order.quantity),
                    max_liquidity_qty,
                    max_cash_qty,
                    max_position_qty,
                    max_borrow_qty,
                    max_locate_qty,
                ),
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
            )

            fill_quantity = min(
                float(order.quantity),
                max_liquidity_qty,
                max_cash_qty,
                max_position_qty,
                max_borrow_qty,
                max_locate_qty,
                max_maintenance_qty,
            )
            fill_quantity = self._normalize_fill_quantity(fill_quantity)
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
                remaining_quantity_by_order[original_order.order_id] = 0.0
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
                remaining_quantity_by_order[original_order.order_id] = 0.0
                continue

            priced_execution = self._price_execution_from_depth(
                symbol=order.symbol,
                side=order.side,
                bar=next_bar,
                requested_quantity=fill_quantity,
                remaining_liquidity=remaining_liquidity_before,
                limit_price=order.limit_price if order.order_type is OrderType.LIMIT else None,
            )
            fill_price = priced_execution.average_fill_price
            gross_amount = priced_execution.gross_amount
            fees = priced_execution.fees
            taxes = priced_execution.taxes
            slippage = priced_execution.slippage
            borrow_rate_tier_allocations = None
            short_borrow_daily_rate_effective = None
            if order.side is ExecutionSide.SHORT_SELL:
                borrow_rate_tier_allocations = allocate_short_borrow_rate_tiers(
                    existing_short_quantity=float(_short_position_quantity(open_short_lots.get(order.symbol, ()))),
                    short_quantity=float(fill_quantity),
                    rate_tiers=short_borrow_rate_tiers,
                    default_daily_rate=short_borrow_daily_rate,
                )
                short_borrow_daily_rate_effective = _effective_short_borrow_daily_rate(borrow_rate_tier_allocations)
            fill_metadata = {
                **attempt_metadata,
                "requested_quantity": float(order.quantity),
                "filled_quantity": float(fill_quantity),
                "unfilled_quantity": float(order.quantity - fill_quantity),
                "partial_fill": bool(fill_quantity < float(order.quantity)),
                "reference_open": priced_execution.reference_price,
                "execution_timing": run_spec.execution_timing.value,
                "cash_before": total_cash_before,
                "available_cash_before": free_cash_before,
                "settled_cash_before": free_cash_before,
                "pending_proceeds_before": pending_proceeds_before,
                "held_short_proceeds_before": held_short_proceeds_before,
                "intraday_credit_used_before": intraday_credit_used_before,
                "intraday_credit_headroom_before": intraday_credit_headroom_before,
                "margin_loan_before": margin_loan_before,
                "margin_headroom_before": margin_headroom_before,
                "buying_power_before": buying_power_before,
                "covering_power_before": covering_power_before,
                "maintenance_margin_requirement_before": maintenance_requirement_before,
                "maintenance_margin_excess_before": maintenance_excess_before,
                "maintenance_margin_target_excess_before": maintenance_target_excess_before,
                "house_maintenance_margin_buffer_ratio": house_maintenance_margin_buffer_ratio,
                "bar_liquidity_before": (
                    None if remaining_liquidity_before == float("inf") else float(remaining_liquidity_before)
                ),
                "liquidity_pool": self._liquidity_pool_name(side=order.side, bar=next_bar),
                "borrow_capacity_before": (
                    None if borrow_capacity_before == float("inf") else float(borrow_capacity_before)
                ),
                "locate_capacity_before": (
                    None if locate_capacity_before == float("inf") else float(locate_capacity_before)
                ),
                "position_quantity_before": float(open_long_positions.get(order.symbol, 0.0)),
                "short_position_quantity_before": float(_short_position_quantity(open_short_lots.get(order.symbol, ()))),
                "depth_levels_consumed": priced_execution.consumed_levels,
                "depth_level_count_consumed": int(len(priced_execution.consumed_levels)),
                "source": "long_short_next_open_execution",
            }
            if borrow_rate_tier_allocations is not None:
                fill_metadata["borrow_rate_tier_allocations"] = borrow_rate_tier_allocations
                fill_metadata["short_borrow_daily_rate"] = float(short_borrow_daily_rate)
                fill_metadata["short_borrow_daily_rate_effective"] = float(short_borrow_daily_rate_effective)
            filled_quantity_by_order_id[original_order.order_id] = float(
                filled_quantity_by_order_id.get(original_order.order_id, 0.0) + fill_quantity
            )
            lineage_filled_quantity_after = self._lineage_filled_quantity_total(
                order=original_order,
                filled_quantity_by_order_id=filled_quantity_by_order_id,
            )
            lineage_remaining_quantity_after = max(0.0, float(original_order.quantity - lineage_filled_quantity_after))
            fill_metadata["lineage_filled_quantity_after"] = float(lineage_filled_quantity_after)
            fill_metadata["lineage_remaining_quantity_after"] = float(lineage_remaining_quantity_after)
            provisional_fill = build_fill(
                order=order,
                quantity=fill_quantity,
                fill_date=str(next_bar["trade_date"]),
                fill_id=self._build_fill_id(order=original_order, attempt=attempt),
                fill_price=fill_price,
                gross_amount=gross_amount,
                fees=fees,
                slippage=slippage,
                taxes=taxes,
                metadata=fill_metadata,
            )
            (
                free_cash,
                held_short_proceeds,
                pending_proceeds,
                open_long_positions,
                open_short_lots,
                intraday_credit_used,
                margin_loan,
            ) = self._apply_fill_to_state(
                fill=provisional_fill,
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
            )
            remaining_liquidity_after = self._consume_bar_liquidity(
                remaining_liquidity=remaining_liquidity_before,
                consumed_quantity=fill_quantity,
            )
            remaining_liquidity_by_bar[liquidity_key] = remaining_liquidity_after
            borrow_capacity_after = self._consume_borrow_capacity(
                order=order,
                borrow_key=liquidity_key,
                borrow_capacity_before=borrow_capacity_before,
                consumed_quantity=fill_quantity,
                remaining_borrow_by_bar=remaining_borrow_by_bar,
            )
            locate_capacity_after = self._locate_capacity_after_fill(
                order=order,
                next_bar=next_bar,
                open_short_lots=open_short_lots,
            )
            fill_metadata["cash_after"] = float(free_cash + held_short_proceeds)
            fill_metadata["available_cash_after"] = float(free_cash)
            fill_metadata["settled_cash_after"] = float(free_cash)
            fill_metadata["pending_proceeds_after"] = float(pending_cash_total(pending_proceeds))
            fill_metadata["held_short_proceeds_after"] = float(held_short_proceeds)
            fill_metadata["intraday_credit_used_after"] = float(intraday_credit_used)
            fill_metadata["intraday_credit_headroom_after"] = remaining_intraday_credit_headroom(
                intraday_credit_limit=intraday_credit_limit,
                intraday_credit_used=intraday_credit_used,
            )
            fill_metadata["margin_loan_after"] = float(margin_loan)
            fill_metadata["margin_headroom_after"] = remaining_margin_headroom(
                max_margin_loan=max_margin_loan,
                margin_loan=margin_loan,
            )
            fill_metadata["buying_power_after"] = total_buying_power(
                settled_cash=free_cash,
                buckets=pending_proceeds,
                intraday_credit_used=intraday_credit_used,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=margin_loan,
                max_margin_loan=max_margin_loan,
            )
            fill_metadata["covering_power_after"] = total_covering_power(
                free_cash=free_cash,
                held_short_proceeds=held_short_proceeds,
                buckets=pending_proceeds,
                intraday_credit_used=intraday_credit_used,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=margin_loan,
                max_margin_loan=max_margin_loan,
            )
            maintenance_requirement_after, maintenance_excess_after = self._maintenance_margin_state(
                cash_balance=free_cash + held_short_proceeds,
                pending_proceeds=pending_proceeds,
                margin_loan=margin_loan,
                open_long_positions=open_long_positions,
                open_short_positions=self._short_positions_by_symbol(open_short_lots),
                trade_date=str(next_bar["trade_date"]),
                market_data=market_data,
                long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                short_maintenance_margin_ratio=short_maintenance_margin_ratio,
            )
            maintenance_target_excess_after = maintenance_margin_excess_threshold(
                maintenance_requirement=maintenance_requirement_after,
                buffer_ratio=house_maintenance_margin_buffer_ratio,
            )
            fill_metadata["maintenance_margin_requirement_after"] = maintenance_requirement_after
            fill_metadata["maintenance_margin_excess_after"] = maintenance_excess_after
            fill_metadata["maintenance_margin_target_excess_after"] = maintenance_target_excess_after
            fill_metadata["bar_liquidity_after"] = (
                None if remaining_liquidity_after == float("inf") else float(remaining_liquidity_after)
            )
            fill_metadata["borrow_capacity_after"] = (
                None if borrow_capacity_after == float("inf") else float(borrow_capacity_after)
            )
            fill_metadata["locate_capacity_after"] = (
                None if locate_capacity_after == float("inf") else float(locate_capacity_after)
            )
            fill_metadata["position_quantity_after"] = float(open_long_positions.get(order.symbol, 0.0))
            fill_metadata["short_position_quantity_after"] = float(
                _short_position_quantity(open_short_lots.get(order.symbol, ()))
            )
            fills.append(
                build_fill(
                    order=order,
                    quantity=fill_quantity,
                    fill_date=str(next_bar["trade_date"]),
                    fill_id=self._build_fill_id(order=original_order, attempt=attempt),
                    fill_price=fill_price,
                    gross_amount=gross_amount,
                    fees=fees,
                    slippage=slippage,
                    taxes=taxes,
                    metadata=fill_metadata,
                )
            )
            remaining_quantity_after = float(lineage_remaining_quantity_after)
            remaining_quantity_by_order[original_order.order_id] = remaining_quantity_after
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
                remaining_quantity_by_order[original_order.order_id] = 0.0

        if active_execution_date is not None and run_trade_dates and active_execution_date in run_trade_dates:
            for trade_date in _trade_dates_after(
                trade_dates=run_trade_dates,
                start_date=active_execution_date,
                end_date=run_trade_dates[-1],
            ):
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
                    from_date=active_execution_date,
                    to_date=trade_date,
                    trade_dates=calendar_trade_dates,
                    market_data=market_data,
                    margin_interest_daily_rate=margin_interest_daily_rate,
                    short_borrow_daily_rate=short_borrow_daily_rate,
                )
                active_execution_date = trade_date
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
                    trade_date=trade_date,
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
                    trade_date=trade_date,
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

        for order in sorted(executable_orders, key=self._order_sort_key):
            action = control_actions.get(order.order_id)
            if action is None or not self._supports_pending_control(order=order):
                continue
            current_order = self._effective_order_for_control_action(
                order=order,
                action=action,
                modify_actions=modify_actions_by_target.get(order.order_id, ()),
            )
            remaining_quantity = min(
                float(remaining_quantity_by_order.get(order.order_id, current_order.quantity)),
                self._lineage_remaining_quantity(
                    order=current_order,
                    filled_quantity_by_order_id=filled_quantity_by_order_id,
                ),
            )
            if remaining_quantity <= 1e-9:
                continue
            action_order = order_by_id.get(action.action_order_id)
            rejections.append(
                self._build_control_terminal_rejection(
                    order=current_order,
                    action=action,
                    action_order=action_order,
                    remaining_quantity=remaining_quantity,
                )
            )
            if action_order is not None:
                events.append(
                    self._build_control_ack_event(
                        action=action,
                        action_order=action_order,
                        target_order=current_order,
                        remaining_quantity=remaining_quantity,
                    )
                )
            remaining_quantity_by_order[order.order_id] = 0.0
        return ExecutionResult(
            fills=tuple(fills),
            events=tuple(sorted(events, key=self._order_event_sort_key)),
            rejections=tuple(rejections),
        )

    def _apply_fill_to_state(
        self,
        *,
        fill: Fill,
        free_cash: float,
        held_short_proceeds: float,
        pending_proceeds: Sequence[PendingCashBucket],
        open_long_positions: dict[str, float],
        open_short_lots: dict[str, tuple[PositionLot, ...]],
        intraday_credit_used: float,
        intraday_credit_limit: float,
        margin_loan: float,
        max_margin_loan: float,
        trade_dates: Sequence[str],
        settlement_lag: int,
    ) -> tuple[
        float,
        float,
        tuple[PendingCashBucket, ...],
        dict[str, float],
        dict[str, tuple[PositionLot, ...]],
        float,
        float,
    ]:
        next_long_positions = dict(open_long_positions)
        next_short_lots = dict(open_short_lots)

        if fill.side is ExecutionSide.BUY:
            free_cash, pending_proceeds, intraday_credit_used, margin_loan = spend_cash_with_credit_and_margin(
                amount=float(fill.gross_amount + fill.fees + fill.taxes),
                settled_cash=free_cash,
                buckets=pending_proceeds,
                intraday_credit_used=intraday_credit_used,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=margin_loan,
                max_margin_loan=max_margin_loan,
            )
            next_long_positions[fill.symbol] = next_long_positions.get(fill.symbol, 0.0) + float(fill.quantity)
            return (
                float(free_cash),
                float(held_short_proceeds),
                pending_proceeds,
                next_long_positions,
                next_short_lots,
                float(intraday_credit_used),
                float(margin_loan),
            )

        if fill.side is ExecutionSide.SELL:
            release_date = _resolve_cash_settlement_date(
                trade_date=fill.trade_date,
                trade_dates=trade_dates,
                settlement_lag=settlement_lag,
            )
            net_proceeds = float(fill.gross_amount - fill.fees - fill.taxes)
            if release_date is None:
                pending_proceeds = add_pending_cash(
                    amount=net_proceeds,
                    release_date="9999-12-31",
                    buckets=pending_proceeds,
                )
            elif release_date <= fill.trade_date:
                free_cash, intraday_credit_used, margin_loan = apply_released_cash_with_credit_and_margin(
                    amount=net_proceeds,
                    settled_cash=free_cash,
                    intraday_credit_used=intraday_credit_used,
                    margin_loan=margin_loan,
                )
            else:
                pending_proceeds = add_pending_cash(
                    amount=net_proceeds,
                    release_date=release_date,
                    buckets=pending_proceeds,
                )
            remaining_qty = max(0.0, next_long_positions.get(fill.symbol, 0.0) - float(fill.quantity))
            if remaining_qty > 0:
                next_long_positions[fill.symbol] = remaining_qty
            else:
                next_long_positions.pop(fill.symbol, None)
            return (
                float(free_cash),
                float(held_short_proceeds),
                pending_proceeds,
                next_long_positions,
                next_short_lots,
                float(intraday_credit_used),
                float(margin_loan),
            )

        if fill.side is ExecutionSide.SHORT_SELL:
            net_proceeds = float(fill.gross_amount - fill.fees - fill.taxes)
            if net_proceeds < 0:
                raise InvalidEngineRequestError(
                    f"Short sell fill for symbol={fill.symbol!r} cannot have negative net proceeds."
                )
            next_short_lots[fill.symbol] = next_short_lots.get(fill.symbol, ()) + open_short_lot(fill=fill)
            return (
                float(free_cash),
                float(held_short_proceeds + net_proceeds),
                tuple(sorted(pending_proceeds, key=lambda item: (item.release_date, item.amount))),
                next_long_positions,
                next_short_lots,
                float(intraday_credit_used),
                float(margin_loan),
            )

        if fill.side is ExecutionSide.BUY_TO_COVER:
            remaining_lots, _, released_collateral = consume_short_lots(
                open_lots=next_short_lots.get(fill.symbol, ()),
                fill=fill,
            )
            next_held_short_proceeds = float(held_short_proceeds - released_collateral)
            if next_held_short_proceeds < -1e-9:
                raise InvalidEngineRequestError("Released short collateral exceeded held short proceeds.")
            next_held_short_proceeds = max(0.0, next_held_short_proceeds)
            free_cash, pending_proceeds, intraday_credit_used, margin_loan = apply_cover_against_short_collateral(
                cover_cost=float(fill.gross_amount + fill.fees + fill.taxes),
                released_collateral=released_collateral,
                free_cash=free_cash,
                pending_proceeds=pending_proceeds,
                intraday_credit_used=intraday_credit_used,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=margin_loan,
                max_margin_loan=max_margin_loan,
            )
            next_short_lots[fill.symbol] = remaining_lots
            if not remaining_lots:
                next_short_lots.pop(fill.symbol, None)
            return (
                float(free_cash),
                float(next_held_short_proceeds),
                pending_proceeds,
                next_long_positions,
                next_short_lots,
                float(intraday_credit_used),
                float(margin_loan),
            )

        raise InvalidEngineRequestError(
            "LongShortNextOpenExecutionPolicy only supports BUY/SELL/SHORT_SELL/BUY_TO_COVER fills."
        )

    def _apply_forced_locate_closeouts_for_date(
        self,
        *,
        trade_date: str,
        market_data,
        free_cash: float,
        held_short_proceeds: float,
        pending_proceeds: Sequence[PendingCashBucket],
        open_long_positions: dict[str, float],
        open_short_lots: dict[str, tuple[PositionLot, ...]],
        intraday_credit_used: float,
        intraday_credit_limit: float,
        margin_loan: float,
        max_margin_loan: float,
        trade_dates: Sequence[str],
        settlement_lag: int,
        remaining_liquidity_by_bar: dict[tuple[str, str, str], float],
    ) -> tuple[
        float,
        float,
        tuple[PendingCashBucket, ...],
        dict[str, float],
        dict[str, tuple[PositionLot, ...]],
        float,
        float,
        tuple[Fill, ...],
        tuple[OrderRejection, ...],
        dict[tuple[str, str, str], float],
    ]:
        if self.short_locate_available_col is None or not open_short_lots:
            return (
                float(free_cash),
                float(held_short_proceeds),
                tuple(pending_proceeds),
                dict(open_long_positions),
                dict(open_short_lots),
                float(intraday_credit_used),
                float(margin_loan),
                (),
                (),
                dict(remaining_liquidity_by_bar),
            )

        next_free_cash = float(free_cash)
        next_held_short_proceeds = float(held_short_proceeds)
        next_pending = tuple(pending_proceeds)
        next_open_long_positions = dict(open_long_positions)
        next_open_short_lots = dict(open_short_lots)
        next_intraday_credit_used = float(intraday_credit_used)
        next_margin_loan = float(margin_loan)
        next_remaining_liquidity = dict(remaining_liquidity_by_bar)
        generated_fills: list[Fill] = []
        generated_rejections = []

        while next_open_short_lots:
            closeout_executed = False
            unresolved_rejection = None
            for symbol in sorted(next_open_short_lots, key=str.casefold):
                short_quantity = float(_short_position_quantity(next_open_short_lots[symbol]))
                if short_quantity <= 0:
                    continue
                bar = self._lookup_bar_on_date(symbol=symbol, trade_date=trade_date, market_data=market_data)
                locate_limit = resolve_short_locate_capacity(
                    bar=bar,
                    quantity_col=self.short_locate_available_col,
                )
                if locate_limit == float("inf") or short_quantity <= locate_limit + 1e-9:
                    continue

                required_closeout_quantity = float(short_quantity - locate_limit)
                locate_recall_order = Order(
                    order_id=f"locate-recall:{trade_date}:{symbol}:buy_to_cover:{len(generated_fills) + 1}",
                    trade_date=trade_date,
                    symbol=symbol,
                    side=ExecutionSide.BUY_TO_COVER,
                    quantity=required_closeout_quantity,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="locate_recall_closeout",
                    metadata={
                        "system_generated": True,
                        "forced_closeout": True,
                        "locate_recall": True,
                        "closeout_reason": "locate_recall",
                    },
                )
                blocking_reason_code = self.tradability_guard.rejection_reason(side=ExecutionSide.BUY_TO_COVER, bar=bar)
                liquidity_key = self._liquidity_key(
                    symbol=symbol,
                    trade_date=trade_date,
                    side=ExecutionSide.BUY_TO_COVER,
                    bar=bar,
                )
                remaining_liquidity_before = next_remaining_liquidity.get(
                    liquidity_key,
                    self._bar_liquidity_capacity(side=ExecutionSide.BUY_TO_COVER, bar=bar),
                )
                reference_price, _ = self._current_reference_price(
                    symbol=symbol,
                    side=ExecutionSide.BUY_TO_COVER,
                    bar=bar,
                    remaining_liquidity=remaining_liquidity_before,
                )
                max_liquidity_qty = self._max_liquidity_quantity(
                    side=ExecutionSide.BUY_TO_COVER,
                    bar=bar,
                    requested_quantity=required_closeout_quantity,
                    remaining_liquidity=remaining_liquidity_before,
                )
                covering_power_before = total_covering_power(
                    free_cash=next_free_cash,
                    held_short_proceeds=next_held_short_proceeds,
                    buckets=next_pending,
                    intraday_credit_used=next_intraday_credit_used,
                    intraday_credit_limit=intraday_credit_limit,
                    margin_loan=next_margin_loan,
                    max_margin_loan=max_margin_loan,
                )
                max_cash_qty = self._max_affordable_quantity_from_depth(
                    side=ExecutionSide.BUY_TO_COVER,
                    symbol=symbol,
                    bar=bar,
                    remaining_liquidity=remaining_liquidity_before,
                    buying_power=covering_power_before,
                )
                if blocking_reason_code:
                    if unresolved_rejection is None:
                        unresolved_rejection = self._build_forced_closeout_rejection(
                            order=locate_recall_order,
                            reason_code="forced_closeout_untradable",
                            message=(
                                "Locate recall closeout remained unresolved because the short position "
                                "was not tradable on the current bar."
                            ),
                            closeout_reason="locate_recall",
                            required_closeout_quantity=required_closeout_quantity,
                            remaining_closeout_quantity=required_closeout_quantity,
                            bar_liquidity_before=remaining_liquidity_before,
                            blocking_reason_code=blocking_reason_code,
                            available_cash=next_free_cash,
                            held_short_proceeds=next_held_short_proceeds,
                            pending_proceeds=float(pending_cash_total(next_pending)),
                            intraday_credit_used=next_intraday_credit_used,
                            intraday_credit_headroom=remaining_intraday_credit_headroom(
                                intraday_credit_limit=intraday_credit_limit,
                                intraday_credit_used=next_intraday_credit_used,
                            ),
                            margin_loan=next_margin_loan,
                            margin_headroom=remaining_margin_headroom(
                                max_margin_loan=max_margin_loan,
                                margin_loan=next_margin_loan,
                            ),
                            covering_power=covering_power_before,
                            extra_metadata={
                                "locate_limit_before": None if locate_limit == float("inf") else float(locate_limit),
                                "locate_required_reduction_before": required_closeout_quantity,
                                "short_position_quantity_before": short_quantity,
                                "liquidity_pool": self._liquidity_pool_name(side=ExecutionSide.BUY_TO_COVER, bar=bar),
                            },
                        )
                    continue
                if max_liquidity_qty <= 0:
                    if unresolved_rejection is None:
                        unresolved_rejection = self._build_forced_closeout_rejection(
                            order=locate_recall_order,
                            reason_code="forced_closeout_insufficient_liquidity",
                            message=(
                                "Locate recall closeout remained unresolved because bar liquidity "
                                "could not satisfy the minimum executable lot."
                            ),
                            closeout_reason="locate_recall",
                            required_closeout_quantity=required_closeout_quantity,
                            remaining_closeout_quantity=required_closeout_quantity,
                            bar_liquidity_before=remaining_liquidity_before,
                            available_cash=next_free_cash,
                            held_short_proceeds=next_held_short_proceeds,
                            pending_proceeds=float(pending_cash_total(next_pending)),
                            intraday_credit_used=next_intraday_credit_used,
                            intraday_credit_headroom=remaining_intraday_credit_headroom(
                                intraday_credit_limit=intraday_credit_limit,
                                intraday_credit_used=next_intraday_credit_used,
                            ),
                            margin_loan=next_margin_loan,
                            margin_headroom=remaining_margin_headroom(
                                max_margin_loan=max_margin_loan,
                                margin_loan=next_margin_loan,
                            ),
                            covering_power=covering_power_before,
                            extra_metadata={
                                "locate_limit_before": None if locate_limit == float("inf") else float(locate_limit),
                                "locate_required_reduction_before": required_closeout_quantity,
                                "short_position_quantity_before": short_quantity,
                                "liquidity_pool": self._liquidity_pool_name(side=ExecutionSide.BUY_TO_COVER, bar=bar),
                            },
                        )
                    continue
                if max_cash_qty <= 0:
                    if unresolved_rejection is None:
                        unresolved_rejection = self._build_forced_closeout_rejection(
                            order=locate_recall_order,
                            reason_code="forced_closeout_insufficient_cash",
                            message=(
                                "Locate recall closeout remained unresolved because covering power "
                                "could not fund the minimum executable lot."
                            ),
                            closeout_reason="locate_recall",
                            required_closeout_quantity=required_closeout_quantity,
                            remaining_closeout_quantity=required_closeout_quantity,
                            bar_liquidity_before=remaining_liquidity_before,
                            available_cash=next_free_cash,
                            held_short_proceeds=next_held_short_proceeds,
                            pending_proceeds=float(pending_cash_total(next_pending)),
                            intraday_credit_used=next_intraday_credit_used,
                            intraday_credit_headroom=remaining_intraday_credit_headroom(
                                intraday_credit_limit=intraday_credit_limit,
                                intraday_credit_used=next_intraday_credit_used,
                            ),
                            margin_loan=next_margin_loan,
                            margin_headroom=remaining_margin_headroom(
                                max_margin_loan=max_margin_loan,
                                margin_loan=next_margin_loan,
                            ),
                            covering_power=covering_power_before,
                            extra_metadata={
                                "locate_limit_before": None if locate_limit == float("inf") else float(locate_limit),
                                "locate_required_reduction_before": required_closeout_quantity,
                                "short_position_quantity_before": short_quantity,
                                "liquidity_pool": self._liquidity_pool_name(side=ExecutionSide.BUY_TO_COVER, bar=bar),
                            },
                        )
                    continue
                fill_quantity = self._normalize_fill_quantity(
                    min(required_closeout_quantity, short_quantity, max_liquidity_qty, max_cash_qty)
                )
                if fill_quantity <= 0:
                    if unresolved_rejection is None:
                        unresolved_rejection = self._build_forced_closeout_rejection(
                            order=locate_recall_order,
                            reason_code="forced_closeout_unresolved",
                            message=(
                                "Locate recall closeout remained unresolved after evaluating the "
                                "currently executable quantity."
                            ),
                            closeout_reason="locate_recall",
                            required_closeout_quantity=required_closeout_quantity,
                            remaining_closeout_quantity=required_closeout_quantity,
                            bar_liquidity_before=remaining_liquidity_before,
                            available_cash=next_free_cash,
                            held_short_proceeds=next_held_short_proceeds,
                            pending_proceeds=float(pending_cash_total(next_pending)),
                            intraday_credit_used=next_intraday_credit_used,
                            intraday_credit_headroom=remaining_intraday_credit_headroom(
                                intraday_credit_limit=intraday_credit_limit,
                                intraday_credit_used=next_intraday_credit_used,
                            ),
                            margin_loan=next_margin_loan,
                            margin_headroom=remaining_margin_headroom(
                                max_margin_loan=max_margin_loan,
                                margin_loan=next_margin_loan,
                            ),
                            covering_power=covering_power_before,
                            extra_metadata={
                                "locate_limit_before": None if locate_limit == float("inf") else float(locate_limit),
                                "locate_required_reduction_before": required_closeout_quantity,
                                "short_position_quantity_before": short_quantity,
                                "liquidity_pool": self._liquidity_pool_name(side=ExecutionSide.BUY_TO_COVER, bar=bar),
                            },
                        )
                    continue

                priced_execution = self._price_execution_from_depth(
                    symbol=symbol,
                    side=ExecutionSide.BUY_TO_COVER,
                    bar=bar,
                    requested_quantity=fill_quantity,
                    remaining_liquidity=remaining_liquidity_before,
                )
                fill_price = priced_execution.average_fill_price
                gross_amount = priced_execution.gross_amount
                fees = priced_execution.fees
                taxes = priced_execution.taxes
                slippage = priced_execution.slippage
                fill_metadata = {
                    "requested_quantity": required_closeout_quantity,
                    "filled_quantity": fill_quantity,
                    "unfilled_quantity": float(required_closeout_quantity - fill_quantity),
                    "partial_fill": bool(fill_quantity + 1e-9 < required_closeout_quantity),
                    "reference_open": priced_execution.reference_price,
                    "execution_timing": "locate_recall_closeout",
                    "system_generated": True,
                    "forced_closeout": True,
                    "locate_recall": True,
                    "closeout_reason": "locate_recall",
                    "cash_before": float(next_free_cash + next_held_short_proceeds),
                    "available_cash_before": float(next_free_cash),
                    "settled_cash_before": float(next_free_cash),
                    "pending_proceeds_before": float(pending_cash_total(next_pending)),
                    "held_short_proceeds_before": float(next_held_short_proceeds),
                    "intraday_credit_used_before": float(next_intraday_credit_used),
                    "intraday_credit_headroom_before": remaining_intraday_credit_headroom(
                        intraday_credit_limit=intraday_credit_limit,
                        intraday_credit_used=next_intraday_credit_used,
                    ),
                    "margin_loan_before": float(next_margin_loan),
                    "margin_headroom_before": remaining_margin_headroom(
                        max_margin_loan=max_margin_loan,
                        margin_loan=next_margin_loan,
                    ),
                    "covering_power_before": covering_power_before,
                    "bar_liquidity_before": (
                        None if remaining_liquidity_before == float("inf") else float(remaining_liquidity_before)
                    ),
                    "liquidity_pool": self._liquidity_pool_name(side=ExecutionSide.BUY_TO_COVER, bar=bar),
                    "locate_capacity_before": 0.0,
                    "locate_limit_before": (
                        None if locate_limit == float("inf") else float(locate_limit)
                    ),
                    "locate_required_reduction_before": required_closeout_quantity,
                    "closeout_target_quantity_before": required_closeout_quantity,
                    "position_quantity_before": float(next_open_long_positions.get(symbol, 0.0)),
                    "short_position_quantity_before": short_quantity,
                    "closeout_executable_quantity_before": float(min(max_liquidity_qty, max_cash_qty)),
                    "closeout_liquidity_gap_before": float(max(0.0, required_closeout_quantity - max_liquidity_qty)),
                    "closeout_cash_gap_before": float(max(0.0, required_closeout_quantity - max_cash_qty)),
                    "depth_levels_consumed": priced_execution.consumed_levels,
                    "depth_level_count_consumed": int(len(priced_execution.consumed_levels)),
                    "source": "locate_recall_closeout",
                }
                provisional_fill = build_fill(
                    order=locate_recall_order,
                    quantity=fill_quantity,
                    fill_date=trade_date,
                    fill_price=fill_price,
                    gross_amount=gross_amount,
                    fees=fees,
                    slippage=slippage,
                    taxes=taxes,
                    metadata=fill_metadata,
                )
                (
                    next_free_cash,
                    next_held_short_proceeds,
                    next_pending,
                    next_open_long_positions,
                    next_open_short_lots,
                    next_intraday_credit_used,
                    next_margin_loan,
                ) = self._apply_fill_to_state(
                    fill=provisional_fill,
                    free_cash=next_free_cash,
                    held_short_proceeds=next_held_short_proceeds,
                    pending_proceeds=next_pending,
                    open_long_positions=next_open_long_positions,
                    open_short_lots=next_open_short_lots,
                    intraday_credit_used=next_intraday_credit_used,
                    intraday_credit_limit=intraday_credit_limit,
                    margin_loan=next_margin_loan,
                    max_margin_loan=max_margin_loan,
                    trade_dates=trade_dates,
                    settlement_lag=settlement_lag,
                )
                remaining_liquidity_after = self._consume_bar_liquidity(
                    remaining_liquidity=remaining_liquidity_before,
                    consumed_quantity=fill_quantity,
                )
                next_remaining_liquidity[liquidity_key] = remaining_liquidity_after
                short_quantity_after = float(_short_position_quantity(next_open_short_lots.get(symbol, ())))
                locate_required_reduction_after = max(0.0, float(short_quantity_after - locate_limit))
                fill_metadata["cash_after"] = float(next_free_cash + next_held_short_proceeds)
                fill_metadata["available_cash_after"] = float(next_free_cash)
                fill_metadata["settled_cash_after"] = float(next_free_cash)
                fill_metadata["pending_proceeds_after"] = float(pending_cash_total(next_pending))
                fill_metadata["held_short_proceeds_after"] = float(next_held_short_proceeds)
                fill_metadata["intraday_credit_used_after"] = float(next_intraday_credit_used)
                fill_metadata["intraday_credit_headroom_after"] = remaining_intraday_credit_headroom(
                    intraday_credit_limit=intraday_credit_limit,
                    intraday_credit_used=next_intraday_credit_used,
                )
                fill_metadata["margin_loan_after"] = float(next_margin_loan)
                fill_metadata["margin_headroom_after"] = remaining_margin_headroom(
                    max_margin_loan=max_margin_loan,
                    margin_loan=next_margin_loan,
                )
                fill_metadata["covering_power_after"] = total_covering_power(
                    free_cash=next_free_cash,
                    held_short_proceeds=next_held_short_proceeds,
                    buckets=next_pending,
                    intraday_credit_used=next_intraday_credit_used,
                    intraday_credit_limit=intraday_credit_limit,
                    margin_loan=next_margin_loan,
                    max_margin_loan=max_margin_loan,
                )
                fill_metadata["bar_liquidity_after"] = (
                    None if remaining_liquidity_after == float("inf") else float(remaining_liquidity_after)
                )
                fill_metadata["locate_capacity_after"] = max(0.0, float(locate_limit - short_quantity_after))
                fill_metadata["locate_limit_after"] = (
                    None if locate_limit == float("inf") else float(locate_limit)
                )
                fill_metadata["locate_required_reduction_after"] = locate_required_reduction_after
                fill_metadata["closeout_remaining_quantity_after"] = locate_required_reduction_after
                fill_metadata["closeout_status_after"] = "resolved" if locate_required_reduction_after <= 1e-9 else "partial"
                fill_metadata["position_quantity_after"] = float(next_open_long_positions.get(symbol, 0.0))
                fill_metadata["short_position_quantity_after"] = short_quantity_after
                generated_fills.append(
                    build_fill(
                        order=locate_recall_order,
                        quantity=fill_quantity,
                        fill_date=trade_date,
                        fill_price=fill_price,
                        gross_amount=gross_amount,
                        fees=fees,
                        slippage=slippage,
                        taxes=taxes,
                        metadata=fill_metadata,
                    )
                )
                closeout_executed = True
                break

            if not closeout_executed:
                if unresolved_rejection is not None:
                    generated_rejections.append(unresolved_rejection)
                break

        return (
            float(next_free_cash),
            float(next_held_short_proceeds),
            next_pending,
            next_open_long_positions,
            next_open_short_lots,
            float(next_intraday_credit_used),
            float(next_margin_loan),
            tuple(generated_fills),
            tuple(generated_rejections),
            next_remaining_liquidity,
        )

    def _apply_forced_maintenance_liquidations_for_date(
        self,
        *,
        trade_date: str,
        market_data,
        free_cash: float,
        held_short_proceeds: float,
        pending_proceeds: Sequence[PendingCashBucket],
        open_long_positions: dict[str, float],
        open_short_lots: dict[str, tuple[PositionLot, ...]],
        intraday_credit_used: float,
        intraday_credit_limit: float,
        margin_loan: float,
        max_margin_loan: float,
        trade_dates: Sequence[str],
        settlement_lag: int,
        long_maintenance_margin_ratio: float,
        short_maintenance_margin_ratio: float,
        house_maintenance_margin_buffer_ratio: float,
        remaining_liquidity_by_bar: dict[tuple[str, str, str], float],
    ) -> tuple[
        float,
        float,
        tuple[PendingCashBucket, ...],
        dict[str, float],
        dict[str, tuple[PositionLot, ...]],
        float,
        float,
        tuple[Fill, ...],
        tuple[OrderRejection, ...],
        dict[tuple[str, str, str], float],
    ]:
        if (
            long_maintenance_margin_ratio <= 0
            and short_maintenance_margin_ratio <= 0
        ) or (not open_long_positions and not open_short_lots):
            return (
                float(free_cash),
                float(held_short_proceeds),
                tuple(pending_proceeds),
                dict(open_long_positions),
                dict(open_short_lots),
                float(intraday_credit_used),
                float(margin_loan),
                (),
                (),
                dict(remaining_liquidity_by_bar),
            )

        next_free_cash = float(free_cash)
        next_held_short_proceeds = float(held_short_proceeds)
        next_pending = tuple(pending_proceeds)
        next_open_long_positions = dict(open_long_positions)
        next_open_short_lots = dict(open_short_lots)
        next_intraday_credit_used = float(intraday_credit_used)
        next_margin_loan = float(margin_loan)
        next_remaining_liquidity = dict(remaining_liquidity_by_bar)
        generated_fills: list[Fill] = []
        generated_rejections = []

        while next_open_long_positions or next_open_short_lots:
            maintenance_requirement_before, maintenance_excess_before = self._maintenance_margin_state(
                cash_balance=next_free_cash + next_held_short_proceeds,
                pending_proceeds=next_pending,
                margin_loan=next_margin_loan,
                open_long_positions=next_open_long_positions,
                open_short_positions=self._short_positions_by_symbol(next_open_short_lots),
                trade_date=trade_date,
                market_data=market_data,
                long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                short_maintenance_margin_ratio=short_maintenance_margin_ratio,
            )
            maintenance_target_excess_before = maintenance_margin_excess_threshold(
                maintenance_requirement=maintenance_requirement_before,
                buffer_ratio=house_maintenance_margin_buffer_ratio,
            )
            if maintenance_margin_is_satisfied(
                maintenance_excess_value=maintenance_excess_before,
                maintenance_requirement=maintenance_requirement_before,
                buffer_ratio=house_maintenance_margin_buffer_ratio,
            ):
                break
            closeout_trigger_kind = self._maintenance_closeout_trigger_kind(
                maintenance_excess=maintenance_excess_before,
                maintenance_target_excess=maintenance_target_excess_before,
                house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
            )
            closeout_target_shortfall_before = self._closeout_target_shortfall(
                maintenance_excess=maintenance_excess_before,
                maintenance_target_excess=maintenance_target_excess_before,
            )

            liquidation_executed = False
            unresolved_rejection = None
            buying_power_before = total_buying_power(
                settled_cash=next_free_cash,
                buckets=next_pending,
                intraday_credit_used=next_intraday_credit_used,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=next_margin_loan,
                max_margin_loan=max_margin_loan,
            )
            covering_power_before = total_covering_power(
                free_cash=next_free_cash,
                held_short_proceeds=next_held_short_proceeds,
                buckets=next_pending,
                intraday_credit_used=next_intraday_credit_used,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=next_margin_loan,
                max_margin_loan=max_margin_loan,
            )

            for candidate in self._forced_liquidation_candidates(
                trade_date=trade_date,
                market_data=market_data,
                open_long_positions=next_open_long_positions,
                open_short_lots=next_open_short_lots,
                long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                short_maintenance_margin_ratio=short_maintenance_margin_ratio,
            ):
                side = candidate.side
                symbol = candidate.symbol
                position_quantity = float(candidate.quantity)
                bar = self._lookup_bar_on_date(symbol=symbol, trade_date=trade_date, market_data=market_data)
                liquidity_key = self._liquidity_key(
                    symbol=symbol,
                    trade_date=trade_date,
                    side=side,
                    bar=bar,
                )
                remaining_liquidity_before = next_remaining_liquidity.get(
                    liquidity_key,
                    self._bar_liquidity_capacity(side=side, bar=bar),
                )
                max_liquidity_qty = self._max_liquidity_quantity(
                    side=side,
                    bar=bar,
                    requested_quantity=position_quantity,
                    remaining_liquidity=remaining_liquidity_before,
                )
                liquidation_order = Order(
                    order_id=f"forced-maintenance:{trade_date}:{symbol}:{side.value}:{len(generated_fills) + 1}",
                    trade_date=trade_date,
                    symbol=symbol,
                    side=side,
                    quantity=position_quantity,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="forced_maintenance_liquidation",
                    metadata={
                        "system_generated": True,
                        "forced_closeout": True,
                        "forced_liquidation": True,
                        "closeout_reason": "maintenance_margin_call",
                        "closeout_trigger_kind": closeout_trigger_kind,
                        "liquidation_reason": "maintenance_margin_call",
                    },
                )
                max_cash_qty = (
                    self._max_affordable_quantity_from_depth(
                        side=side,
                        symbol=symbol,
                        bar=bar,
                        remaining_liquidity=remaining_liquidity_before,
                        buying_power=covering_power_before,
                    )
                    if side is ExecutionSide.BUY_TO_COVER
                    else position_quantity
                )
                required_closeout_quantity = self._required_maintenance_closeout_quantity(
                    order=liquidation_order,
                    execution_date=trade_date,
                    market_data=market_data,
                    bar=bar,
                    remaining_liquidity=remaining_liquidity_before,
                    upper_bound=position_quantity,
                    free_cash=next_free_cash,
                    held_short_proceeds=next_held_short_proceeds,
                    pending_proceeds=next_pending,
                    open_long_positions=next_open_long_positions,
                    open_short_lots=next_open_short_lots,
                    intraday_credit_used=next_intraday_credit_used,
                    intraday_credit_limit=intraday_credit_limit,
                    margin_loan=next_margin_loan,
                    max_margin_loan=max_margin_loan,
                    trade_dates=trade_dates,
                    settlement_lag=settlement_lag,
                    long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                    short_maintenance_margin_ratio=short_maintenance_margin_ratio,
                    house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
                )
                liquidation_order = replace(liquidation_order, quantity=float(required_closeout_quantity))
                extra_metadata = {
                    "position_quantity_before": float(next_open_long_positions.get(symbol, 0.0)),
                    "short_position_quantity_before": float(_short_position_quantity(next_open_short_lots.get(symbol, ()))),
                    "liquidity_pool": self._liquidity_pool_name(side=side, bar=bar),
                    "closeout_trigger_kind": closeout_trigger_kind,
                    "closeout_target_shortfall_before": closeout_target_shortfall_before,
                    "closeout_candidate_rank": int(candidate.candidate_rank),
                    "closeout_candidate_count": int(candidate.candidate_count),
                    "closeout_maintenance_burden_before": float(candidate.maintenance_burden),
                }
                blocking_reason_code = self.tradability_guard.rejection_reason(side=side, bar=bar)
                if blocking_reason_code:
                    if unresolved_rejection is None:
                        unresolved_rejection = self._build_forced_closeout_rejection(
                            order=liquidation_order,
                            reason_code="forced_closeout_untradable",
                            message=(
                                "Forced maintenance closeout remained unresolved because the selected "
                                "position was not tradable on the current bar."
                            ),
                            closeout_reason="maintenance_margin_call",
                            required_closeout_quantity=required_closeout_quantity,
                            remaining_closeout_quantity=required_closeout_quantity,
                            bar_liquidity_before=remaining_liquidity_before,
                            blocking_reason_code=blocking_reason_code,
                            maintenance_requirement=maintenance_requirement_before,
                            maintenance_excess=maintenance_excess_before,
                            maintenance_target_excess=maintenance_target_excess_before,
                            house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
                            available_cash=next_free_cash,
                            held_short_proceeds=next_held_short_proceeds,
                            pending_proceeds=float(pending_cash_total(next_pending)),
                            intraday_credit_used=next_intraday_credit_used,
                            intraday_credit_headroom=remaining_intraday_credit_headroom(
                                intraday_credit_limit=intraday_credit_limit,
                                intraday_credit_used=next_intraday_credit_used,
                            ),
                            margin_loan=next_margin_loan,
                            margin_headroom=remaining_margin_headroom(
                                max_margin_loan=max_margin_loan,
                                margin_loan=next_margin_loan,
                            ),
                            buying_power=buying_power_before,
                            covering_power=covering_power_before,
                            extra_metadata=extra_metadata,
                        )
                    continue
                if max_liquidity_qty <= 0:
                    if unresolved_rejection is None:
                        unresolved_rejection = self._build_forced_closeout_rejection(
                            order=liquidation_order,
                            reason_code="forced_closeout_insufficient_liquidity",
                            message=(
                                "Forced maintenance closeout remained unresolved because bar liquidity "
                                "could not satisfy the minimum executable lot."
                            ),
                            closeout_reason="maintenance_margin_call",
                            required_closeout_quantity=required_closeout_quantity,
                            remaining_closeout_quantity=required_closeout_quantity,
                            bar_liquidity_before=remaining_liquidity_before,
                            maintenance_requirement=maintenance_requirement_before,
                            maintenance_excess=maintenance_excess_before,
                            maintenance_target_excess=maintenance_target_excess_before,
                            house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
                            available_cash=next_free_cash,
                            held_short_proceeds=next_held_short_proceeds,
                            pending_proceeds=float(pending_cash_total(next_pending)),
                            intraday_credit_used=next_intraday_credit_used,
                            intraday_credit_headroom=remaining_intraday_credit_headroom(
                                intraday_credit_limit=intraday_credit_limit,
                                intraday_credit_used=next_intraday_credit_used,
                            ),
                            margin_loan=next_margin_loan,
                            margin_headroom=remaining_margin_headroom(
                                max_margin_loan=max_margin_loan,
                                margin_loan=next_margin_loan,
                            ),
                            buying_power=buying_power_before,
                            covering_power=covering_power_before,
                            extra_metadata=extra_metadata,
                        )
                    continue
                if side is ExecutionSide.BUY_TO_COVER and max_cash_qty <= 0:
                    if unresolved_rejection is None:
                        unresolved_rejection = self._build_forced_closeout_rejection(
                            order=liquidation_order,
                            reason_code="forced_closeout_insufficient_cash",
                            message=(
                                "Forced maintenance closeout remained unresolved because covering power "
                                "could not fund the minimum executable lot."
                            ),
                            closeout_reason="maintenance_margin_call",
                            required_closeout_quantity=required_closeout_quantity,
                            remaining_closeout_quantity=required_closeout_quantity,
                            bar_liquidity_before=remaining_liquidity_before,
                            maintenance_requirement=maintenance_requirement_before,
                            maintenance_excess=maintenance_excess_before,
                            maintenance_target_excess=maintenance_target_excess_before,
                            house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
                            available_cash=next_free_cash,
                            held_short_proceeds=next_held_short_proceeds,
                            pending_proceeds=float(pending_cash_total(next_pending)),
                            intraday_credit_used=next_intraday_credit_used,
                            intraday_credit_headroom=remaining_intraday_credit_headroom(
                                intraday_credit_limit=intraday_credit_limit,
                                intraday_credit_used=next_intraday_credit_used,
                            ),
                            margin_loan=next_margin_loan,
                            margin_headroom=remaining_margin_headroom(
                                max_margin_loan=max_margin_loan,
                                margin_loan=next_margin_loan,
                            ),
                            buying_power=buying_power_before,
                            covering_power=covering_power_before,
                            extra_metadata=extra_metadata,
                        )
                    continue

                liquidation_quantity = self._required_closeout_execution_quantity(
                    required_quantity=required_closeout_quantity,
                    max_executable_quantity=min(max_liquidity_qty, max_cash_qty),
                )
                if liquidation_quantity <= 0:
                    if unresolved_rejection is None:
                        unresolved_rejection = self._build_forced_closeout_rejection(
                            order=liquidation_order,
                            reason_code="forced_closeout_unresolved",
                            message=(
                                "Forced maintenance closeout remained unresolved after evaluating the "
                                "currently executable quantity."
                            ),
                            closeout_reason="maintenance_margin_call",
                            required_closeout_quantity=required_closeout_quantity,
                            remaining_closeout_quantity=required_closeout_quantity,
                            bar_liquidity_before=remaining_liquidity_before,
                            maintenance_requirement=maintenance_requirement_before,
                            maintenance_excess=maintenance_excess_before,
                            maintenance_target_excess=maintenance_target_excess_before,
                            house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
                            available_cash=next_free_cash,
                            held_short_proceeds=next_held_short_proceeds,
                            pending_proceeds=float(pending_cash_total(next_pending)),
                            intraday_credit_used=next_intraday_credit_used,
                            intraday_credit_headroom=remaining_intraday_credit_headroom(
                                intraday_credit_limit=intraday_credit_limit,
                                intraday_credit_used=next_intraday_credit_used,
                            ),
                            margin_loan=next_margin_loan,
                            margin_headroom=remaining_margin_headroom(
                                max_margin_loan=max_margin_loan,
                                margin_loan=next_margin_loan,
                            ),
                            buying_power=buying_power_before,
                            covering_power=covering_power_before,
                            extra_metadata=extra_metadata,
                        )
                    continue

                priced_execution = self._price_execution_from_depth(
                    symbol=symbol,
                    side=side,
                    bar=bar,
                    requested_quantity=liquidation_quantity,
                    remaining_liquidity=remaining_liquidity_before,
                )
                fill_price = priced_execution.average_fill_price
                gross_amount = priced_execution.gross_amount
                fees = priced_execution.fees
                taxes = priced_execution.taxes
                slippage = priced_execution.slippage
                requested_closeout_quantity = float(max(liquidation_order.quantity, liquidation_quantity))
                fill_metadata = {
                    "requested_quantity": requested_closeout_quantity,
                    "filled_quantity": liquidation_quantity,
                    "unfilled_quantity": float(max(0.0, requested_closeout_quantity - liquidation_quantity)),
                    "partial_fill": bool(liquidation_quantity + 1e-9 < requested_closeout_quantity),
                    "reference_open": priced_execution.reference_price,
                    "execution_timing": "forced_maintenance_liquidation",
                    "system_generated": True,
                    "forced_closeout": True,
                    "forced_liquidation": True,
                    "closeout_reason": "maintenance_margin_call",
                    "closeout_trigger_kind": closeout_trigger_kind,
                    "liquidation_reason": "maintenance_margin_call",
                    "cash_before": float(next_free_cash + next_held_short_proceeds),
                    "available_cash_before": float(next_free_cash),
                    "settled_cash_before": float(next_free_cash),
                    "pending_proceeds_before": float(pending_cash_total(next_pending)),
                    "held_short_proceeds_before": float(next_held_short_proceeds),
                    "intraday_credit_used_before": float(next_intraday_credit_used),
                    "intraday_credit_headroom_before": remaining_intraday_credit_headroom(
                        intraday_credit_limit=intraday_credit_limit,
                        intraday_credit_used=next_intraday_credit_used,
                    ),
                    "margin_loan_before": float(next_margin_loan),
                    "margin_headroom_before": remaining_margin_headroom(
                        max_margin_loan=max_margin_loan,
                        margin_loan=next_margin_loan,
                    ),
                    "buying_power_before": buying_power_before,
                    "covering_power_before": covering_power_before,
                    "maintenance_margin_requirement_before": maintenance_requirement_before,
                    "maintenance_margin_excess_before": maintenance_excess_before,
                    "maintenance_margin_target_excess_before": maintenance_target_excess_before,
                    "house_maintenance_margin_buffer_ratio": house_maintenance_margin_buffer_ratio,
                    "bar_liquidity_before": (
                        None if remaining_liquidity_before == float("inf") else float(remaining_liquidity_before)
                    ),
                    "liquidity_pool": self._liquidity_pool_name(side=side, bar=bar),
                    "closeout_target_shortfall_before": closeout_target_shortfall_before,
                    "closeout_candidate_rank": int(candidate.candidate_rank),
                    "closeout_candidate_count": int(candidate.candidate_count),
                    "closeout_maintenance_burden_before": float(candidate.maintenance_burden),
                    "borrow_capacity_before": None,
                    "position_quantity_before": float(next_open_long_positions.get(symbol, 0.0)),
                    "short_position_quantity_before": float(_short_position_quantity(next_open_short_lots.get(symbol, ()))),
                    "closeout_target_quantity_before": required_closeout_quantity,
                    "closeout_executable_quantity_before": float(min(max_liquidity_qty, max_cash_qty)),
                    "closeout_liquidity_gap_before": float(max(0.0, required_closeout_quantity - max_liquidity_qty)),
                    "closeout_cash_gap_before": (
                        float(max(0.0, required_closeout_quantity - max_cash_qty))
                        if side is ExecutionSide.BUY_TO_COVER
                        else 0.0
                    ),
                    "depth_levels_consumed": priced_execution.consumed_levels,
                    "depth_level_count_consumed": int(len(priced_execution.consumed_levels)),
                    "source": "forced_maintenance_liquidation",
                }
                provisional_fill = build_fill(
                    order=liquidation_order,
                    quantity=liquidation_quantity,
                    fill_date=trade_date,
                    fill_price=fill_price,
                    gross_amount=gross_amount,
                    fees=fees,
                    slippage=slippage,
                    taxes=taxes,
                    metadata=fill_metadata,
                )
                (
                    next_free_cash,
                    next_held_short_proceeds,
                    next_pending,
                    next_open_long_positions,
                    next_open_short_lots,
                    next_intraday_credit_used,
                    next_margin_loan,
                ) = self._apply_fill_to_state(
                    fill=provisional_fill,
                    free_cash=next_free_cash,
                    held_short_proceeds=next_held_short_proceeds,
                    pending_proceeds=next_pending,
                    open_long_positions=next_open_long_positions,
                    open_short_lots=next_open_short_lots,
                    intraday_credit_used=next_intraday_credit_used,
                    intraday_credit_limit=intraday_credit_limit,
                    margin_loan=next_margin_loan,
                    max_margin_loan=max_margin_loan,
                    trade_dates=trade_dates,
                    settlement_lag=settlement_lag,
                )
                remaining_liquidity_after = self._consume_bar_liquidity(
                    remaining_liquidity=remaining_liquidity_before,
                    consumed_quantity=liquidation_quantity,
                )
                next_remaining_liquidity[liquidity_key] = remaining_liquidity_after
                maintenance_requirement_after, maintenance_excess_after = self._maintenance_margin_state(
                    cash_balance=next_free_cash + next_held_short_proceeds,
                    pending_proceeds=next_pending,
                    margin_loan=next_margin_loan,
                    open_long_positions=next_open_long_positions,
                    open_short_positions=self._short_positions_by_symbol(next_open_short_lots),
                    trade_date=trade_date,
                    market_data=market_data,
                    long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                    short_maintenance_margin_ratio=short_maintenance_margin_ratio,
                )
                maintenance_target_excess_after = maintenance_margin_excess_threshold(
                    maintenance_requirement=maintenance_requirement_after,
                    buffer_ratio=house_maintenance_margin_buffer_ratio,
                )
                fill_metadata["cash_after"] = float(next_free_cash + next_held_short_proceeds)
                fill_metadata["available_cash_after"] = float(next_free_cash)
                fill_metadata["settled_cash_after"] = float(next_free_cash)
                fill_metadata["pending_proceeds_after"] = float(pending_cash_total(next_pending))
                fill_metadata["held_short_proceeds_after"] = float(next_held_short_proceeds)
                fill_metadata["intraday_credit_used_after"] = float(next_intraday_credit_used)
                fill_metadata["intraday_credit_headroom_after"] = remaining_intraday_credit_headroom(
                    intraday_credit_limit=intraday_credit_limit,
                    intraday_credit_used=next_intraday_credit_used,
                )
                fill_metadata["margin_loan_after"] = float(next_margin_loan)
                fill_metadata["margin_headroom_after"] = remaining_margin_headroom(
                    max_margin_loan=max_margin_loan,
                    margin_loan=next_margin_loan,
                )
                fill_metadata["buying_power_after"] = total_buying_power(
                    settled_cash=next_free_cash,
                    buckets=next_pending,
                    intraday_credit_used=next_intraday_credit_used,
                    intraday_credit_limit=intraday_credit_limit,
                    margin_loan=next_margin_loan,
                    max_margin_loan=max_margin_loan,
                )
                fill_metadata["covering_power_after"] = total_covering_power(
                    free_cash=next_free_cash,
                    held_short_proceeds=next_held_short_proceeds,
                    buckets=next_pending,
                    intraday_credit_used=next_intraday_credit_used,
                    intraday_credit_limit=intraday_credit_limit,
                    margin_loan=next_margin_loan,
                    max_margin_loan=max_margin_loan,
                )
                fill_metadata["maintenance_margin_requirement_after"] = maintenance_requirement_after
                fill_metadata["maintenance_margin_excess_after"] = maintenance_excess_after
                fill_metadata["maintenance_margin_target_excess_after"] = maintenance_target_excess_after
                fill_metadata["bar_liquidity_after"] = (
                    None if remaining_liquidity_after == float("inf") else float(remaining_liquidity_after)
                )
                fill_metadata["borrow_capacity_after"] = None
                fill_metadata["position_quantity_after"] = float(next_open_long_positions.get(symbol, 0.0))
                fill_metadata["short_position_quantity_after"] = float(
                    _short_position_quantity(next_open_short_lots.get(symbol, ()))
                )
                fill_metadata["closeout_remaining_quantity_after"] = max(
                    0.0,
                    float(required_closeout_quantity - liquidation_quantity),
                )
                fill_metadata["closeout_status_after"] = (
                    "resolved"
                    if maintenance_margin_is_satisfied(
                        maintenance_excess_value=maintenance_excess_after,
                        maintenance_requirement=maintenance_requirement_after,
                        buffer_ratio=house_maintenance_margin_buffer_ratio,
                    )
                    else "partial"
                )
                generated_fills.append(
                    build_fill(
                        order=liquidation_order,
                        quantity=liquidation_quantity,
                        fill_date=trade_date,
                        fill_price=fill_price,
                        gross_amount=gross_amount,
                        fees=fees,
                        slippage=slippage,
                        taxes=taxes,
                        metadata=fill_metadata,
                    )
                )
                liquidation_executed = True
                break

            if not liquidation_executed:
                if unresolved_rejection is not None:
                    generated_rejections.append(unresolved_rejection)
                break

        return (
            float(next_free_cash),
            float(next_held_short_proceeds),
            next_pending,
            next_open_long_positions,
            next_open_short_lots,
            float(next_intraday_credit_used),
            float(next_margin_loan),
            tuple(generated_fills),
            tuple(generated_rejections),
            next_remaining_liquidity,
        )

    def _forced_liquidation_candidates(
        self,
        *,
        trade_date: str,
        market_data,
        open_long_positions: dict[str, float],
        open_short_lots: dict[str, tuple[PositionLot, ...]],
        long_maintenance_margin_ratio: float,
        short_maintenance_margin_ratio: float,
    ) -> tuple[_ForcedLiquidationCandidate, ...]:
        candidates: list[tuple[float, int, str, ExecutionSide, float]] = []
        if long_maintenance_margin_ratio > 0:
            for symbol in sorted(open_long_positions, key=str.casefold):
                quantity = float(open_long_positions[symbol])
                if quantity <= 0:
                    continue
                reference_price = self._margin_reference_price(
                    symbol=symbol,
                    trade_date=trade_date,
                    market_data=market_data,
                )
                burden = float(quantity * reference_price * long_maintenance_margin_ratio)
                candidates.append((-burden, 1, symbol, ExecutionSide.SELL, quantity))
        if short_maintenance_margin_ratio > 0:
            for symbol in sorted(open_short_lots, key=str.casefold):
                quantity = float(_short_position_quantity(open_short_lots[symbol]))
                if quantity <= 0:
                    continue
                reference_price = self._margin_reference_price(
                    symbol=symbol,
                    trade_date=trade_date,
                    market_data=market_data,
                )
                burden = float(quantity * reference_price * short_maintenance_margin_ratio)
                candidates.append((-burden, 0, symbol, ExecutionSide.BUY_TO_COVER, quantity))
        ordered = sorted(candidates, key=lambda item: (item[0], item[1], item[2]))
        candidate_count = len(ordered)
        return tuple(
            _ForcedLiquidationCandidate(
                side=side,
                symbol=symbol,
                quantity=float(quantity),
                maintenance_burden=float(-burden),
                candidate_rank=index,
                candidate_count=candidate_count,
            )
            for index, (burden, _, symbol, side, quantity) in enumerate(ordered, start=1)
        )

    def _minimum_liquidation_quantity(
        self,
        *,
        order: Order,
        execution_date: str,
        market_data,
        bar: dict[str, object] | None = None,
        remaining_liquidity: float | None = None,
        upper_bound: float,
        free_cash: float,
        held_short_proceeds: float,
        pending_proceeds: Sequence[PendingCashBucket],
        open_long_positions: dict[str, float],
        open_short_lots: dict[str, tuple[PositionLot, ...]],
        intraday_credit_used: float,
        intraday_credit_limit: float,
        margin_loan: float,
        max_margin_loan: float,
        trade_dates: Sequence[str],
        settlement_lag: int,
        long_maintenance_margin_ratio: float,
        short_maintenance_margin_ratio: float,
        house_maintenance_margin_buffer_ratio: float,
    ) -> float:
        normalized_upper_bound = self._normalize_fill_quantity(upper_bound)
        if normalized_upper_bound <= 0:
            return 0.0
        if not self._passes_maintenance_check_for_quantity(
            order=order,
            execution_date=execution_date,
            quantity=normalized_upper_bound,
            market_data=market_data,
            bar=bar,
            remaining_liquidity=remaining_liquidity,
            free_cash=free_cash,
            held_short_proceeds=held_short_proceeds,
            pending_proceeds=pending_proceeds,
            open_long_positions=open_long_positions,
            open_short_lots=open_short_lots,
            intraday_credit_used=intraday_credit_used,
            intraday_credit_limit=intraday_credit_limit,
            margin_loan=margin_loan,
            max_margin_loan=max_margin_loan,
            trade_dates=trade_dates,
            settlement_lag=settlement_lag,
            long_maintenance_margin_ratio=long_maintenance_margin_ratio,
            short_maintenance_margin_ratio=short_maintenance_margin_ratio,
            house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
        ):
            return float(normalized_upper_bound)

        low = 1
        high = int(normalized_upper_bound // self.lot_size)
        best = high
        while low <= high:
            mid = (low + high) // 2
            candidate = float(mid * self.lot_size)
            if self._passes_maintenance_check_for_quantity(
                order=order,
                execution_date=execution_date,
                quantity=candidate,
                market_data=market_data,
                bar=bar,
                remaining_liquidity=remaining_liquidity,
                free_cash=free_cash,
                held_short_proceeds=held_short_proceeds,
                pending_proceeds=pending_proceeds,
                open_long_positions=open_long_positions,
                open_short_lots=open_short_lots,
                intraday_credit_used=intraday_credit_used,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=margin_loan,
                max_margin_loan=max_margin_loan,
                trade_dates=trade_dates,
                settlement_lag=settlement_lag,
                long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                short_maintenance_margin_ratio=short_maintenance_margin_ratio,
                house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
            ):
                best = mid
                high = mid - 1
            else:
                low = mid + 1
        return float(best * self.lot_size)

    def _max_maintenance_quantity(
        self,
        *,
        order: Order,
        execution_date: str,
        market_data,
        bar: dict[str, object] | None = None,
        remaining_liquidity: float | None = None,
        upper_bound: float,
        free_cash: float,
        held_short_proceeds: float,
        pending_proceeds: Sequence[PendingCashBucket],
        open_long_positions: dict[str, float],
        open_short_lots: dict[str, tuple[PositionLot, ...]],
        intraday_credit_used: float,
        intraday_credit_limit: float,
        margin_loan: float,
        max_margin_loan: float,
        trade_dates: Sequence[str],
        settlement_lag: int,
        long_maintenance_margin_ratio: float,
        short_maintenance_margin_ratio: float,
        house_maintenance_margin_buffer_ratio: float,
    ) -> float:
        normalized_upper_bound = self._normalize_fill_quantity(upper_bound)
        if order.side not in {ExecutionSide.BUY, ExecutionSide.SHORT_SELL}:
            return float(order.quantity)
        if (
            (order.side is ExecutionSide.BUY and long_maintenance_margin_ratio <= 0)
            or (order.side is ExecutionSide.SHORT_SELL and short_maintenance_margin_ratio <= 0)
            or normalized_upper_bound <= 0
        ):
            return float(order.quantity)
        if self._passes_maintenance_check_for_quantity(
            order=order,
            execution_date=execution_date,
            quantity=normalized_upper_bound,
            market_data=market_data,
            bar=bar,
            remaining_liquidity=remaining_liquidity,
            free_cash=free_cash,
            held_short_proceeds=held_short_proceeds,
            pending_proceeds=pending_proceeds,
            open_long_positions=open_long_positions,
            open_short_lots=open_short_lots,
            intraday_credit_used=intraday_credit_used,
            intraday_credit_limit=intraday_credit_limit,
            margin_loan=margin_loan,
            max_margin_loan=max_margin_loan,
            trade_dates=trade_dates,
            settlement_lag=settlement_lag,
            long_maintenance_margin_ratio=long_maintenance_margin_ratio,
            short_maintenance_margin_ratio=short_maintenance_margin_ratio,
            house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
        ):
            return float(order.quantity)

        low = 0
        high = int(normalized_upper_bound // self.lot_size)
        best = 0
        while low <= high:
            mid = (low + high) // 2
            candidate = float(mid * self.lot_size)
            if self._passes_maintenance_check_for_quantity(
                order=order,
                execution_date=execution_date,
                quantity=candidate,
                market_data=market_data,
                bar=bar,
                remaining_liquidity=remaining_liquidity,
                free_cash=free_cash,
                held_short_proceeds=held_short_proceeds,
                pending_proceeds=pending_proceeds,
                open_long_positions=open_long_positions,
                open_short_lots=open_short_lots,
                intraday_credit_used=intraday_credit_used,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=margin_loan,
                max_margin_loan=max_margin_loan,
                trade_dates=trade_dates,
                settlement_lag=settlement_lag,
                long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                short_maintenance_margin_ratio=short_maintenance_margin_ratio,
                house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
            ):
                best = mid
                low = mid + 1
            else:
                high = mid - 1
        return float(best * self.lot_size)

    def _required_maintenance_closeout_quantity(
        self,
        *,
        order: Order,
        execution_date: str,
        market_data,
        bar: dict[str, object] | None = None,
        remaining_liquidity: float | None = None,
        upper_bound: float,
        free_cash: float,
        held_short_proceeds: float,
        pending_proceeds: Sequence[PendingCashBucket],
        open_long_positions: dict[str, float],
        open_short_lots: dict[str, tuple[PositionLot, ...]],
        intraday_credit_used: float,
        intraday_credit_limit: float,
        margin_loan: float,
        max_margin_loan: float,
        trade_dates: Sequence[str],
        settlement_lag: int,
        long_maintenance_margin_ratio: float,
        short_maintenance_margin_ratio: float,
        house_maintenance_margin_buffer_ratio: float,
    ) -> float:
        if upper_bound <= 0:
            return 0.0
        if not self._passes_maintenance_check_for_quantity(
            order=order,
            execution_date=execution_date,
            quantity=float(upper_bound),
            market_data=market_data,
            bar=bar,
            remaining_liquidity=remaining_liquidity,
            free_cash=free_cash,
            held_short_proceeds=held_short_proceeds,
            pending_proceeds=pending_proceeds,
            open_long_positions=open_long_positions,
            open_short_lots=open_short_lots,
            intraday_credit_used=intraday_credit_used,
            intraday_credit_limit=intraday_credit_limit,
            margin_loan=margin_loan,
            max_margin_loan=max_margin_loan,
            trade_dates=trade_dates,
            settlement_lag=settlement_lag,
            long_maintenance_margin_ratio=long_maintenance_margin_ratio,
            short_maintenance_margin_ratio=short_maintenance_margin_ratio,
            house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
        ):
            return float(upper_bound)

        low = 0.0
        high = float(upper_bound)
        for _ in range(40):
            candidate = (low + high) / 2.0
            if self._passes_maintenance_check_for_quantity(
                order=order,
                execution_date=execution_date,
                quantity=candidate,
                market_data=market_data,
                bar=bar,
                remaining_liquidity=remaining_liquidity,
                free_cash=free_cash,
                held_short_proceeds=held_short_proceeds,
                pending_proceeds=pending_proceeds,
                open_long_positions=open_long_positions,
                open_short_lots=open_short_lots,
                intraday_credit_used=intraday_credit_used,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=margin_loan,
                max_margin_loan=max_margin_loan,
                trade_dates=trade_dates,
                settlement_lag=settlement_lag,
                long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                short_maintenance_margin_ratio=short_maintenance_margin_ratio,
                house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
            ):
                high = candidate
            else:
                low = candidate
        return float(high)

    def _passes_maintenance_check_for_quantity(
        self,
        *,
        order: Order,
        execution_date: str,
        quantity: float,
        market_data,
        bar: dict[str, object] | None = None,
        remaining_liquidity: float | None = None,
        free_cash: float,
        held_short_proceeds: float,
        pending_proceeds: Sequence[PendingCashBucket],
        open_long_positions: dict[str, float],
        open_short_lots: dict[str, tuple[PositionLot, ...]],
        intraday_credit_used: float,
        intraday_credit_limit: float,
        margin_loan: float,
        max_margin_loan: float,
        trade_dates: Sequence[str],
        settlement_lag: int,
        long_maintenance_margin_ratio: float,
        short_maintenance_margin_ratio: float,
        house_maintenance_margin_buffer_ratio: float,
    ) -> bool:
        if quantity <= 0:
            return True
        try:
            (
                next_free_cash,
                next_held_short_proceeds,
                next_pending_proceeds,
                next_open_long_positions,
                next_open_short_lots,
                _,
                next_margin_loan,
            ) = self._preview_state_after_fill(
                order=order,
                execution_date=execution_date,
                quantity=quantity,
                market_data=market_data,
                bar=bar,
                remaining_liquidity=remaining_liquidity,
                free_cash=free_cash,
                held_short_proceeds=held_short_proceeds,
                pending_proceeds=pending_proceeds,
                open_long_positions=open_long_positions,
                open_short_lots=open_short_lots,
                intraday_credit_used=intraday_credit_used,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=margin_loan,
                max_margin_loan=max_margin_loan,
                trade_dates=trade_dates,
                settlement_lag=settlement_lag,
            )
            maintenance_requirement_after, maintenance_excess_after = self._maintenance_margin_state(
                cash_balance=next_free_cash + next_held_short_proceeds,
                pending_proceeds=next_pending_proceeds,
                margin_loan=next_margin_loan,
                open_long_positions=next_open_long_positions,
                open_short_positions=self._short_positions_by_symbol(next_open_short_lots),
                trade_date=execution_date,
                market_data=market_data,
                long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                short_maintenance_margin_ratio=short_maintenance_margin_ratio,
            )
        except InvalidEngineRequestError:
            return False
        return maintenance_margin_is_satisfied(
            maintenance_excess_value=maintenance_excess_after,
            maintenance_requirement=maintenance_requirement_after,
            buffer_ratio=house_maintenance_margin_buffer_ratio,
        )

    def _preview_state_after_fill(
        self,
        *,
        order: Order,
        execution_date: str,
        quantity: float,
        market_data,
        bar: dict[str, object] | None = None,
        remaining_liquidity: float | None = None,
        free_cash: float,
        held_short_proceeds: float,
        pending_proceeds: Sequence[PendingCashBucket],
        open_long_positions: dict[str, float],
        open_short_lots: dict[str, tuple[PositionLot, ...]],
        intraday_credit_used: float,
        intraday_credit_limit: float,
        margin_loan: float,
        max_margin_loan: float,
        trade_dates: Sequence[str],
        settlement_lag: int,
    ) -> tuple[
        float,
        float,
        tuple[PendingCashBucket, ...],
        dict[str, float],
        dict[str, tuple[PositionLot, ...]],
        float,
        float,
    ]:
        execution_bar = (
            bar
            if bar is not None
            else self._lookup_bar_on_date(symbol=order.symbol, trade_date=execution_date, market_data=market_data)
        )
        priced_execution = self._price_execution_from_depth(
            symbol=order.symbol,
            side=order.side,
            bar=execution_bar,
            requested_quantity=quantity,
            remaining_liquidity=remaining_liquidity,
            limit_price=order.limit_price if order.order_type is OrderType.LIMIT else None,
            enforce_lot_size=False,
        )
        preview_fill = build_fill(
            order=order,
            quantity=quantity,
            fill_date=execution_date,
            fill_price=priced_execution.average_fill_price,
            gross_amount=priced_execution.gross_amount,
            fees=priced_execution.fees,
            slippage=0.0,
            taxes=priced_execution.taxes,
            metadata={"source": "maintenance_preview"},
        )
        return self._apply_fill_to_state(
            fill=preview_fill,
            free_cash=free_cash,
            held_short_proceeds=held_short_proceeds,
            pending_proceeds=pending_proceeds,
            open_long_positions=open_long_positions,
            open_short_lots=open_short_lots,
            intraday_credit_used=intraday_credit_used,
            intraday_credit_limit=intraday_credit_limit,
            margin_loan=margin_loan,
            max_margin_loan=max_margin_loan,
            trade_dates=trade_dates,
            settlement_lag=settlement_lag,
        )

    def _maintenance_margin_state(
        self,
        *,
        cash_balance: float,
        pending_proceeds: Sequence[PendingCashBucket],
        margin_loan: float,
        open_long_positions: dict[str, float],
        open_short_positions: dict[str, float],
        trade_date: str,
        market_data,
        long_maintenance_margin_ratio: float,
        short_maintenance_margin_ratio: float,
    ) -> tuple[float, float]:
        market_value_long = self._position_market_value(
            positions=open_long_positions,
            trade_date=trade_date,
            market_data=market_data,
        )
        market_value_short = self._position_market_value(
            positions=open_short_positions,
            trade_date=trade_date,
            market_data=market_data,
        )
        equity = float(cash_balance + pending_cash_total(pending_proceeds) + market_value_long - market_value_short - margin_loan)
        requirement = maintenance_margin_requirement(
            market_value_long=market_value_long,
            market_value_short=market_value_short,
            long_maintenance_margin_ratio=long_maintenance_margin_ratio,
            short_maintenance_margin_ratio=short_maintenance_margin_ratio,
        )
        return requirement, maintenance_margin_excess(
            equity=equity,
            maintenance_requirement=requirement,
        )

    def _short_positions_by_symbol(
        self,
        open_short_lots: dict[str, tuple[PositionLot, ...]],
    ) -> dict[str, float]:
        return {
            symbol: _short_position_quantity(open_short_lots[symbol])
            for symbol in sorted(open_short_lots, key=str.casefold)
            if _short_position_quantity(open_short_lots[symbol]) > 0
        }

    def _zero_fill_rejection(
        self,
        *,
        order: Order,
        next_bar: dict[str, object],
        max_liquidity_qty: float,
        max_cash_qty: float,
        max_position_qty: float,
        free_cash: float,
        held_short_proceeds: float,
        pending_proceeds: float,
        intraday_credit_used: float,
        intraday_credit_headroom: float,
        margin_loan: float,
        margin_headroom: float,
        buying_power: float,
        covering_power: float,
        borrow_capacity: float,
        locate_capacity: float,
        maintenance_requirement: float,
        maintenance_excess: float,
        maintenance_target_excess: float,
        max_maintenance_qty: float,
        house_maintenance_margin_buffer_ratio: float,
    ):
        common_metadata = self._build_order_attempt_metadata(
            order=order,
            attempt=_ResolvedOrderAttempt(
                order=order,
                next_bar=next_bar,
                execution_date=str(next_bar["trade_date"]),
            ),
            attempt_quantity=float(order.quantity),
        )
        common_metadata["next_bar_trade_date"] = str(next_bar["trade_date"])
        if order.side is ExecutionSide.SELL and max_position_qty <= 0:
            return build_execution_rejection(
                order=order,
                reason_code="no_position",
                message="Sell order had no executable long position.",
                metadata=common_metadata,
            )
        if order.side is ExecutionSide.BUY_TO_COVER and max_position_qty <= 0:
            return build_execution_rejection(
                order=order,
                reason_code="no_position",
                message="Buy-to-cover order had no executable short position.",
                metadata=common_metadata,
            )
        if order.side is ExecutionSide.SHORT_SELL and borrow_capacity <= 0:
            return build_execution_rejection(
                order=order,
                reason_code="insufficient_borrow",
                message="Short-sell order had no borrow availability on the execution bar.",
                metadata=common_metadata,
            )
        if order.side is ExecutionSide.SHORT_SELL and locate_capacity <= 0:
            return build_execution_rejection(
                order=order,
                reason_code="insufficient_locate",
                message="Short-sell order had no locate headroom on the execution bar.",
                metadata=common_metadata,
            )
        if max_liquidity_qty <= 0:
            return build_execution_rejection(
                order=order,
                reason_code="insufficient_liquidity",
                message="Next bar liquidity could not satisfy the minimum lot.",
                metadata=common_metadata,
            )
        if order.side is ExecutionSide.SHORT_SELL:
            return build_execution_rejection(
                order=order,
                reason_code="insufficient_liquidity",
                message="Short-sell order could not satisfy the minimum executable lot.",
                metadata=common_metadata,
            )
        if order.side in {ExecutionSide.BUY, ExecutionSide.SHORT_SELL} and max_maintenance_qty <= 0:
            return build_execution_rejection(
                order=order,
                reason_code="insufficient_maintenance_margin",
                message="Order would breach the configured maintenance margin requirement.",
                metadata={
                    **common_metadata,
                    "maintenance_margin_requirement": maintenance_requirement,
                    "maintenance_margin_excess": maintenance_excess,
                    "maintenance_margin_target_excess": maintenance_target_excess,
                    "house_maintenance_margin_buffer_ratio": house_maintenance_margin_buffer_ratio,
                },
            )
        return build_execution_rejection(
            order=order,
            reason_code="insufficient_cash",
            message="Account funding could not support the minimum executable lot.",
            metadata={
                **common_metadata,
                "available_cash": free_cash,
                "settled_cash": free_cash,
                "held_short_proceeds": held_short_proceeds,
                "pending_proceeds": pending_proceeds,
                "intraday_credit_used": intraday_credit_used,
                "intraday_credit_headroom": intraday_credit_headroom,
                "margin_loan": margin_loan,
                "margin_headroom": margin_headroom,
                "buying_power": buying_power,
                "covering_power": covering_power,
                "maintenance_margin_requirement": maintenance_requirement,
                "maintenance_margin_excess": maintenance_excess,
                "maintenance_margin_target_excess": maintenance_target_excess,
                "house_maintenance_margin_buffer_ratio": house_maintenance_margin_buffer_ratio,
            },
        )

    def _partial_fill_rejection(
        self,
        *,
        order: Order,
        next_bar: dict[str, object],
        filled_quantity: float,
        max_liquidity_qty: float,
        max_cash_qty: float,
        max_position_qty: float,
        max_borrow_qty: float,
        max_locate_qty: float,
        max_maintenance_qty: float,
        house_maintenance_margin_buffer_ratio: float,
        maintenance_target_excess: float,
    ):
        if order.side is ExecutionSide.SELL and max_position_qty < float(order.quantity):
            reason_code = "partial_fill_position_limit"
            message = "Sell order exceeded available long position; remainder was rejected."
        elif order.side is ExecutionSide.BUY_TO_COVER and max_position_qty < float(order.quantity):
            reason_code = "partial_fill_position_limit"
            message = "Buy-to-cover order exceeded available short position; remainder was rejected."
        elif (
            order.side is ExecutionSide.SHORT_SELL
            and max_locate_qty < float(order.quantity)
            and max_locate_qty <= max_borrow_qty
            and max_locate_qty <= max_cash_qty
        ):
            reason_code = "partial_fill_locate_limit"
            message = "Short-sell order was partially filled due to locate headroom."
        elif order.side is ExecutionSide.SHORT_SELL and max_borrow_qty < float(order.quantity):
            reason_code = "partial_fill_borrow_limit"
            message = "Short-sell order was partially filled due to borrow availability."
        elif max_liquidity_qty < float(order.quantity) and max_liquidity_qty <= max_cash_qty:
            reason_code = "partial_fill_volume_cap"
            message = "Order was partially filled due to next bar liquidity cap."
        elif (
            order.side in {ExecutionSide.BUY, ExecutionSide.SHORT_SELL}
            and max_maintenance_qty < float(order.quantity)
            and max_maintenance_qty <= max_cash_qty
            and max_maintenance_qty <= max_borrow_qty
        ):
            reason_code = "partial_fill_maintenance_margin"
            message = "Order was partially filled due to the maintenance margin requirement."
        else:
            reason_code = "partial_fill_cash_limit"
            message = "Order was partially filled because account funding could not support the full quantity."

        return build_execution_rejection(
            order=order,
            reason_code=reason_code,
            message=message,
            metadata={
                **self._build_order_attempt_metadata(
                    order=order,
                    attempt=_ResolvedOrderAttempt(
                        order=order,
                        next_bar=next_bar,
                        execution_date=str(next_bar["trade_date"]),
                    ),
                    attempt_quantity=float(order.quantity),
                ),
                "next_bar_trade_date": str(next_bar["trade_date"]),
                "filled_quantity": float(filled_quantity),
                "unfilled_quantity": float(order.quantity - filled_quantity),
                "maintenance_margin_target_excess": maintenance_target_excess,
                "house_maintenance_margin_buffer_ratio": house_maintenance_margin_buffer_ratio,
            },
        )

    def _resolve_short_borrow_daily_rate(self, *, run_spec) -> float:
        return resolve_short_borrow_daily_rate(run_spec=run_spec, override=self.short_borrow_daily_rate)

    def _locate_capacity_before_order(
        self,
        *,
        order: Order,
        next_bar: dict[str, object],
        open_short_lots: dict[str, tuple[PositionLot, ...]],
    ) -> float:
        if order.side is not ExecutionSide.SHORT_SELL:
            return float("inf")
        locate_limit = resolve_short_locate_capacity(
            bar=next_bar,
            quantity_col=self.short_locate_available_col,
        )
        if locate_limit == float("inf"):
            return float("inf")
        current_short_quantity = float(_short_position_quantity(open_short_lots.get(order.symbol, ())))
        return max(0.0, float(locate_limit - current_short_quantity))

    def _locate_capacity_after_fill(
        self,
        *,
        order: Order,
        next_bar: dict[str, object],
        open_short_lots: dict[str, tuple[PositionLot, ...]],
    ) -> float:
        if order.side is not ExecutionSide.SHORT_SELL:
            return float("inf")
        locate_limit = resolve_short_locate_capacity(
            bar=next_bar,
            quantity_col=self.short_locate_available_col,
        )
        if locate_limit == float("inf"):
            return float("inf")
        current_short_quantity = float(_short_position_quantity(open_short_lots.get(order.symbol, ())))
        return max(0.0, float(locate_limit - current_short_quantity))

    def _borrow_capacity_before_order(
        self,
        *,
        order: Order,
        next_bar: dict[str, object],
        borrow_key: tuple[str, str],
        remaining_borrow_by_bar: dict[tuple[str, str], float],
    ) -> float:
        if order.side is not ExecutionSide.SHORT_SELL:
            return float("inf")
        if borrow_key in remaining_borrow_by_bar:
            return float(remaining_borrow_by_bar[borrow_key])
        return resolve_short_borrow_capacity(
            bar=next_bar,
            quantity_col=self.short_borrow_available_col,
        )

    def _consume_borrow_capacity(
        self,
        *,
        order: Order,
        borrow_key: tuple[str, str],
        borrow_capacity_before: float,
        consumed_quantity: float,
        remaining_borrow_by_bar: dict[tuple[str, str], float],
    ) -> float:
        if order.side is not ExecutionSide.SHORT_SELL or borrow_capacity_before == float("inf"):
            return float("inf")
        remaining_capacity = max(0.0, float(borrow_capacity_before - consumed_quantity))
        remaining_borrow_by_bar[borrow_key] = remaining_capacity
        return float(remaining_capacity)

    def _roll_cash_state_to_execution_date(
        self,
        *,
        free_cash: float,
        pending_proceeds: Sequence[PendingCashBucket],
        intraday_credit_used: float,
        margin_loan: float,
        max_margin_loan: float,
        open_short_lots: dict[str, tuple[PositionLot, ...]],
        from_date: str | None,
        to_date: str,
        trade_dates: Sequence[str],
        market_data,
        margin_interest_daily_rate: float,
        short_borrow_daily_rate: float,
    ) -> tuple[float, tuple[PendingCashBucket, ...], float, float, dict[str, tuple[PositionLot, ...]]]:
        if from_date is None or from_date == to_date:
            free_cash, pending_proceeds, margin_loan = settle_pending_cash_with_margin(
                settled_cash=free_cash,
                buckets=pending_proceeds,
                margin_loan=margin_loan,
                trade_date=to_date,
            )
            return free_cash, pending_proceeds, float(intraday_credit_used), margin_loan, dict(open_short_lots)

        transition_dates = _trade_dates_after(
            trade_dates=trade_dates,
            start_date=from_date,
            end_date=to_date,
        )
        next_free_cash = float(free_cash)
        next_pending = tuple(pending_proceeds)
        next_intraday_credit_used = float(intraday_credit_used)
        next_margin_loan = float(margin_loan)
        next_open_short_lots = dict(open_short_lots)

        next_free_cash, next_pending, next_intraday_credit_used, next_margin_loan = close_intraday_credit_day(
            settled_cash=next_free_cash,
            buckets=next_pending,
            intraday_credit_used=next_intraday_credit_used,
            margin_loan=next_margin_loan,
            max_margin_loan=max_margin_loan,
        )
        next_margin_loan, _ = accrue_margin_interest(
            margin_loan=next_margin_loan,
            daily_interest_rate=margin_interest_daily_rate,
        )
        next_free_cash, next_margin_loan, next_open_short_lots = self._accrue_short_borrow_fee_for_date(
            free_cash=next_free_cash,
            margin_loan=next_margin_loan,
            open_short_lots=next_open_short_lots,
            trade_date=from_date,
            market_data=market_data,
            short_borrow_daily_rate=short_borrow_daily_rate,
        )

        for trade_date in transition_dates[:-1]:
            next_free_cash, next_pending, next_margin_loan = settle_pending_cash_with_margin(
                settled_cash=next_free_cash,
                buckets=next_pending,
                margin_loan=next_margin_loan,
                trade_date=trade_date,
            )
            next_margin_loan, _ = accrue_margin_interest(
                margin_loan=next_margin_loan,
                daily_interest_rate=margin_interest_daily_rate,
            )
            next_free_cash, next_margin_loan, next_open_short_lots = self._accrue_short_borrow_fee_for_date(
                free_cash=next_free_cash,
                margin_loan=next_margin_loan,
                open_short_lots=next_open_short_lots,
                trade_date=trade_date,
                market_data=market_data,
                short_borrow_daily_rate=short_borrow_daily_rate,
            )

        next_free_cash, next_pending, next_margin_loan = settle_pending_cash_with_margin(
            settled_cash=next_free_cash,
            buckets=next_pending,
            margin_loan=next_margin_loan,
            trade_date=to_date,
        )
        return next_free_cash, next_pending, 0.0, next_margin_loan, next_open_short_lots

    def _accrue_short_borrow_fee_for_date(
        self,
        *,
        free_cash: float,
        margin_loan: float,
        open_short_lots: dict[str, tuple[PositionLot, ...]],
        trade_date: str,
        market_data,
        short_borrow_daily_rate: float,
    ) -> tuple[float, float, dict[str, tuple[PositionLot, ...]]]:
        if not open_short_lots:
            return float(free_cash), float(margin_loan), dict(open_short_lots)

        next_open_short_lots = dict(open_short_lots)
        total_fee = 0.0
        for symbol in sorted(next_open_short_lots, key=str.casefold):
            updated_lots, borrow_fee = accrue_short_borrow_costs(
                open_lots=next_open_short_lots[symbol],
                trade_date=trade_date,
                market_data=market_data,
                valuation=self.borrow_valuation,
                daily_borrow_rate=short_borrow_daily_rate,
            )
            next_open_short_lots[symbol] = updated_lots
            total_fee += borrow_fee
        next_free_cash, next_margin_loan = apply_short_borrow_fee(
            fee=total_fee,
            free_cash=free_cash,
            margin_loan=margin_loan,
        )
        return float(next_free_cash), float(next_margin_loan), next_open_short_lots


def _effective_short_borrow_daily_rate(
    allocations: Sequence[dict[str, object]],
) -> float:
    total_quantity = sum(float(allocation["quantity"]) for allocation in allocations)
    if total_quantity <= 0:
        return 0.0
    weighted_sum = sum(float(allocation["quantity"]) * float(allocation["daily_rate"]) for allocation in allocations)
    return float(weighted_sum / total_quantity)


def _short_position_quantity(open_lots: Sequence[PositionLot]) -> float:
    return float(sum(lot.quantity for lot in open_lots))


__all__ = ["LongShortNextOpenExecutionPolicy"]
