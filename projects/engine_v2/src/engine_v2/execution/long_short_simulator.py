"""Long-short next-open execution simulator for Engine V2."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

from engine_v2.accounting.valuation import ClosePriceValuation
from engine_v2.api.errors import InvalidEngineRequestError
from engine_v2.domain.cashflow import PendingCashBucket, pending_cash_total
from engine_v2.domain.enums import ExecutionSide, ExecutionTiming, OrderType, TimeInForce
from engine_v2.domain.events import OrderEvent
from engine_v2.domain.fills import Fill
from engine_v2.domain.orders import Order
from engine_v2.domain.positions import PositionLot

from .borrow import (
    allocate_short_borrow_rate_tiers,
    resolve_short_borrow_rate_tiers,
    total_covering_power,
)
from .cash_margin_closeout import _trade_dates_after
from .fill_model import build_fill
from .margin import (
    effective_max_margin_loan,
    maintenance_margin_excess_threshold,
    remaining_intraday_credit_headroom,
    remaining_margin_headroom,
    resolve_intraday_credit_limit,
    resolve_margin_buffer_ratio,
    resolve_margin_interest_daily_rate,
    resolve_max_margin_loan,
    total_buying_power,
)
from .protocols import ExecutionResult
from .rejections import build_execution_rejection
from .simulator import (
    LongOnlyNextOpenExecutionPolicy,
    _ResolvedOrderAttempt,
    _resolve_calendar_trade_dates,
)
from .long_short_borrow_locate import (
    LongShortBorrowLocateMixin,
    _effective_short_borrow_daily_rate,
    _short_position_quantity,
)
from .long_short_maintenance_closeout import LongShortMaintenanceCloseoutMixin


@dataclass(slots=True)
class LongShortNextOpenExecutionPolicy(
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




__all__ = ["LongShortNextOpenExecutionPolicy"]
