"""Shared attempt terminal rejection orchestration for execution policies."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from engine_v2.domain.enums import OrderType, TimeInForce
from engine_v2.domain.orders import Order
from engine_v2.domain.rejections import OrderRejection

from .attempt_decisions import LongOnlyAttemptDecision, LongShortAttemptDecision


@dataclass(frozen=True, slots=True)
class NextBarAttemptContext:
    next_bar: dict[str, object]
    liquidity_key: tuple[str, str, str]
    remaining_liquidity_before: float
    reference_price: float
    reference_price_source: str


def should_defer_gtc_attempt(*, order: Order, attempt: Any, control_action: Any) -> bool:
    return order.tif is TimeInForce.GTC and (not attempt.is_final_attempt or control_action is not None)


def reject_missing_next_bar_attempt(
    *,
    policy: Any,
    original_order: Order,
    order: Order,
    attempt: Any,
    attempt_metadata: dict[str, object],
    runtime_state: Any,
    rejections: list[OrderRejection],
) -> bool:
    if attempt.next_bar is not None:
        return False
    rejections.append(
        policy._build_attempt_rejection(
            order=order,
            attempt=attempt,
            reason_code="no_next_bar",
            message="No tradable next bar was available after the signal date.",
            metadata=attempt_metadata,
        )
    )
    runtime_state.remaining_quantity_by_order[original_order.order_id] = 0.0
    return True


def prepare_next_bar_attempt_context(
    *,
    policy: Any,
    order: Order,
    attempt: Any,
    attempt_metadata: dict[str, object],
    remaining_liquidity_by_bar: dict[tuple[str, str, str], float],
) -> NextBarAttemptContext:
    next_bar = attempt.next_bar
    if next_bar is None:
        raise ValueError("prepare_next_bar_attempt_context requires a resolved next_bar.")
    liquidity_key = policy._liquidity_key(
        symbol=order.symbol,
        trade_date=str(next_bar["trade_date"]),
        side=order.side,
        bar=next_bar,
    )
    remaining_liquidity_before = remaining_liquidity_by_bar.get(
        liquidity_key,
        policy._bar_liquidity_capacity(side=order.side, bar=next_bar),
    )
    reference_price, reference_price_source = policy._current_reference_price(
        symbol=order.symbol,
        side=order.side,
        bar=next_bar,
        remaining_liquidity=remaining_liquidity_before,
    )
    attempt_metadata["reference_price"] = reference_price
    attempt_metadata["reference_price_source"] = reference_price_source
    attempt_metadata["next_bar_trade_date"] = str(next_bar["trade_date"])
    return NextBarAttemptContext(
        next_bar=next_bar,
        liquidity_key=liquidity_key,
        remaining_liquidity_before=remaining_liquidity_before,
        reference_price=reference_price,
        reference_price_source=reference_price_source,
    )


def reject_preflight_attempt(
    *,
    policy: Any,
    original_order: Order,
    order: Order,
    attempt: Any,
    control_action: Any,
    attempt_metadata: dict[str, object],
    runtime_state: Any,
    rejections: list[OrderRejection],
    context: NextBarAttemptContext,
) -> bool:
    if order.order_type is OrderType.LIMIT and not policy._limit_order_is_marketable(
        side=order.side,
        limit_price=order.limit_price,
        reference_price=context.reference_price,
    ):
        if should_defer_gtc_attempt(order=order, attempt=attempt, control_action=control_action):
            return True
        limit_metadata = dict(attempt_metadata)
        limit_metadata["observed_price"] = context.reference_price
        if order.tif is TimeInForce.GTC:
            rejections.append(
                policy._build_gtc_expired_rejection(
                    order=order,
                    attempt=attempt,
                    message="Limit order did not become marketable before the run ended.",
                    last_reason_code="limit_not_reached",
                    metadata=limit_metadata,
                )
            )
        else:
            rejections.append(
                policy._build_attempt_rejection(
                    order=order,
                    attempt=attempt,
                    reason_code=policy._limit_expiration_reason_code(order=order),
                    message=policy._limit_expiration_message(order=order),
                    metadata=limit_metadata,
                )
            )
        runtime_state.remaining_quantity_by_order[original_order.order_id] = 0.0
        return True

    rejection_reason = policy.tradability_guard.rejection_reason(side=order.side, bar=context.next_bar)
    if not rejection_reason:
        return False
    rejection_metadata = dict(attempt_metadata)
    rejection_metadata["blocking_reason_code"] = rejection_reason
    if should_defer_gtc_attempt(order=order, attempt=attempt, control_action=control_action):
        return True
    if order.tif is TimeInForce.GTC:
        rejections.append(
            policy._build_gtc_expired_rejection(
                order=order,
                attempt=attempt,
                message="Limit order expired while the execution bar remained untradable.",
                last_reason_code=rejection_reason,
                metadata=rejection_metadata,
            )
        )
    else:
        rejections.append(
            policy._build_attempt_rejection(
                order=order,
                attempt=attempt,
                reason_code=rejection_reason,
                message=f"Order was rejected by tradability guard: {rejection_reason}.",
                metadata=rejection_metadata,
            )
        )
    runtime_state.remaining_quantity_by_order[original_order.order_id] = 0.0
    return True


def reject_long_only_non_fill_attempt(
    *,
    policy: Any,
    original_order: Order,
    order: Order,
    attempt: Any,
    control_action: Any,
    attempt_metadata: dict[str, object],
    runtime_state: Any,
    rejections: list[OrderRejection],
    next_bar: dict[str, object],
    decision: LongOnlyAttemptDecision,
    house_maintenance_margin_buffer_ratio: float,
) -> bool:
    if order.tif is TimeInForce.FOK and decision.fill_quantity + 1e-9 < float(order.quantity):
        blocker_rejection = (
            _build_long_only_zero_fill_rejection(
                policy=policy,
                order=order,
                next_bar=next_bar,
                decision=decision,
                house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
            )
            if decision.fill_quantity <= 0
            else _build_long_only_partial_fill_rejection(
                policy=policy,
                order=order,
                next_bar=next_bar,
                filled_quantity=decision.fill_quantity,
                decision=decision,
                house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
            )
        )
        fok_metadata = dict(blocker_rejection.metadata)
        fok_metadata.update(attempt_metadata)
        rejections.append(
            policy._build_fok_rejection(
                order=order,
                message="Fill-or-kill order could not be fully executed on the next execution bar.",
                max_fillable_quantity=decision.fill_quantity,
                metadata=fok_metadata,
            )
        )
        runtime_state.remaining_quantity_by_order[original_order.order_id] = 0.0
        return True

    if decision.fill_quantity > 0:
        return False
    zero_fill_rejection = _build_long_only_zero_fill_rejection(
        policy=policy,
        order=order,
        next_bar=next_bar,
        decision=decision,
        house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
    )
    if should_defer_gtc_attempt(order=order, attempt=attempt, control_action=control_action):
        return True
    if order.tif is TimeInForce.GTC:
        zero_metadata = dict(zero_fill_rejection.metadata)
        zero_metadata.update(attempt_metadata)
        rejections.append(
            policy._build_gtc_expired_rejection(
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
    return True


def reject_long_only_unfilled_residual(
    *,
    policy: Any,
    original_order: Order,
    order: Order,
    attempt: Any,
    control_action: Any,
    attempt_metadata: dict[str, object],
    runtime_state: Any,
    rejections: list[OrderRejection],
    next_bar: dict[str, object],
    fill_quantity: float,
    decision: LongOnlyAttemptDecision,
    lineage_filled_quantity_after: float,
    lineage_remaining_quantity_after: float,
    house_maintenance_margin_buffer_ratio: float,
) -> bool:
    remaining_quantity_after = float(lineage_remaining_quantity_after)
    runtime_state.remaining_quantity_by_order[original_order.order_id] = remaining_quantity_after
    if remaining_quantity_after <= 1e-9:
        return False
    if should_defer_gtc_attempt(order=order, attempt=attempt, control_action=control_action):
        return True
    partial_rejection = _build_long_only_partial_fill_rejection(
        policy=policy,
        order=order,
        next_bar=next_bar,
        filled_quantity=fill_quantity,
        decision=decision,
        house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
    )
    if order.tif is TimeInForce.GTC:
        partial_metadata = dict(partial_rejection.metadata)
        partial_metadata.update(attempt_metadata)
        partial_metadata["filled_quantity_total"] = float(lineage_filled_quantity_after)
        partial_metadata["remaining_order_quantity"] = float(lineage_remaining_quantity_after)
        partial_metadata["lineage_filled_quantity_after"] = float(lineage_filled_quantity_after)
        partial_metadata["lineage_remaining_quantity_after"] = float(lineage_remaining_quantity_after)
        rejections.append(
            policy._build_gtc_expired_rejection(
                order=order,
                attempt=attempt,
                message="Limit order expired with unfilled residual quantity before the run ended.",
                last_reason_code=partial_rejection.reason_code,
                metadata=partial_metadata,
            )
        )
    else:
        rejections.append(partial_rejection)
    runtime_state.remaining_quantity_by_order[original_order.order_id] = 0.0
    return True


def reject_long_short_non_fill_attempt(
    *,
    policy: Any,
    original_order: Order,
    order: Order,
    attempt: Any,
    control_action: Any,
    attempt_metadata: dict[str, object],
    runtime_state: Any,
    rejections: list[OrderRejection],
    next_bar: dict[str, object],
    decision: LongShortAttemptDecision,
    house_maintenance_margin_buffer_ratio: float,
) -> bool:
    if order.tif is TimeInForce.FOK and decision.fill_quantity + 1e-9 < float(order.quantity):
        blocker_rejection = (
            _build_long_short_zero_fill_rejection(
                policy=policy,
                order=order,
                next_bar=next_bar,
                decision=decision,
                house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
            )
            if decision.fill_quantity <= 0
            else _build_long_short_partial_fill_rejection(
                policy=policy,
                order=order,
                next_bar=next_bar,
                filled_quantity=decision.fill_quantity,
                decision=decision,
                house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
            )
        )
        fok_metadata = dict(blocker_rejection.metadata)
        fok_metadata.update(attempt_metadata)
        rejections.append(
            policy._build_fok_rejection(
                order=order,
                message="Fill-or-kill order could not be fully executed on the next execution bar.",
                max_fillable_quantity=decision.fill_quantity,
                metadata=fok_metadata,
            )
        )
        runtime_state.remaining_quantity_by_order[original_order.order_id] = 0.0
        return True

    if decision.fill_quantity > 0:
        return False
    zero_fill_rejection = _build_long_short_zero_fill_rejection(
        policy=policy,
        order=order,
        next_bar=next_bar,
        decision=decision,
        house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
    )
    if should_defer_gtc_attempt(order=order, attempt=attempt, control_action=control_action):
        return True
    if order.tif is TimeInForce.GTC:
        zero_metadata = dict(zero_fill_rejection.metadata)
        zero_metadata.update(attempt_metadata)
        rejections.append(
            policy._build_gtc_expired_rejection(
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
    return True


def reject_long_short_unfilled_residual(
    *,
    policy: Any,
    original_order: Order,
    order: Order,
    attempt: Any,
    control_action: Any,
    attempt_metadata: dict[str, object],
    runtime_state: Any,
    rejections: list[OrderRejection],
    next_bar: dict[str, object],
    fill_quantity: float,
    decision: LongShortAttemptDecision,
    lineage_filled_quantity_after: float,
    lineage_remaining_quantity_after: float,
    house_maintenance_margin_buffer_ratio: float,
) -> bool:
    remaining_quantity_after = float(lineage_remaining_quantity_after)
    runtime_state.remaining_quantity_by_order[original_order.order_id] = remaining_quantity_after
    if remaining_quantity_after <= 1e-9:
        return False
    if should_defer_gtc_attempt(order=order, attempt=attempt, control_action=control_action):
        return True
    partial_rejection = _build_long_short_partial_fill_rejection(
        policy=policy,
        order=order,
        next_bar=next_bar,
        filled_quantity=fill_quantity,
        decision=decision,
        house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
    )
    if order.tif is TimeInForce.GTC:
        partial_metadata = dict(partial_rejection.metadata)
        partial_metadata.update(attempt_metadata)
        partial_metadata["filled_quantity_total"] = float(lineage_filled_quantity_after)
        partial_metadata["remaining_order_quantity"] = float(lineage_remaining_quantity_after)
        partial_metadata["lineage_filled_quantity_after"] = float(lineage_filled_quantity_after)
        partial_metadata["lineage_remaining_quantity_after"] = float(lineage_remaining_quantity_after)
        rejections.append(
            policy._build_gtc_expired_rejection(
                order=order,
                attempt=attempt,
                message="Limit order expired with unfilled residual quantity before the run ended.",
                last_reason_code=partial_rejection.reason_code,
                metadata=partial_metadata,
            )
        )
    else:
        rejections.append(partial_rejection)
    runtime_state.remaining_quantity_by_order[original_order.order_id] = 0.0
    return True


def _build_long_only_zero_fill_rejection(
    *,
    policy: Any,
    order: Order,
    next_bar: dict[str, object],
    decision: LongOnlyAttemptDecision,
    house_maintenance_margin_buffer_ratio: float,
) -> OrderRejection:
    return policy._zero_fill_rejection(
        order=order,
        next_bar=next_bar,
        max_liquidity_qty=decision.max_liquidity_qty,
        max_cash_qty=decision.max_cash_qty,
        max_position_qty=decision.max_position_qty,
        settled_cash=decision.settled_cash_before,
        pending_proceeds=decision.pending_proceeds_before,
        intraday_credit_used=decision.intraday_credit_used_before,
        intraday_credit_headroom=decision.intraday_credit_headroom_before,
        margin_loan=decision.margin_loan_before,
        margin_headroom=decision.margin_headroom_before,
        buying_power=decision.buying_power_before,
        maintenance_requirement=decision.maintenance_requirement_before,
        maintenance_excess=decision.maintenance_excess_before,
        maintenance_target_excess=decision.maintenance_target_excess_before,
        max_maintenance_qty=decision.max_maintenance_qty,
        house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
    )


def _build_long_only_partial_fill_rejection(
    *,
    policy: Any,
    order: Order,
    next_bar: dict[str, object],
    filled_quantity: float,
    decision: LongOnlyAttemptDecision,
    house_maintenance_margin_buffer_ratio: float,
) -> OrderRejection:
    return policy._partial_fill_rejection(
        order=order,
        next_bar=next_bar,
        filled_quantity=filled_quantity,
        max_liquidity_qty=decision.max_liquidity_qty,
        max_cash_qty=decision.max_cash_qty,
        max_position_qty=decision.max_position_qty,
        max_maintenance_qty=decision.max_maintenance_qty,
        settled_cash=decision.settled_cash_before,
        pending_proceeds=decision.pending_proceeds_before,
        intraday_credit_used=decision.intraday_credit_used_before,
        intraday_credit_headroom=decision.intraday_credit_headroom_before,
        margin_loan=decision.margin_loan_before,
        margin_headroom=decision.margin_headroom_before,
        buying_power=decision.buying_power_before,
        maintenance_requirement=decision.maintenance_requirement_before,
        maintenance_excess=decision.maintenance_excess_before,
        house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
        maintenance_target_excess=decision.maintenance_target_excess_before,
    )


def _build_long_short_zero_fill_rejection(
    *,
    policy: Any,
    order: Order,
    next_bar: dict[str, object],
    decision: LongShortAttemptDecision,
    house_maintenance_margin_buffer_ratio: float,
) -> OrderRejection:
    return policy._zero_fill_rejection(
        order=order,
        next_bar=next_bar,
        max_liquidity_qty=decision.max_liquidity_qty,
        max_cash_qty=decision.max_cash_qty,
        max_position_qty=decision.max_position_qty,
        free_cash=decision.free_cash_before,
        held_short_proceeds=decision.held_short_proceeds_before,
        pending_proceeds=decision.pending_proceeds_before,
        intraday_credit_used=decision.intraday_credit_used_before,
        intraday_credit_headroom=decision.intraday_credit_headroom_before,
        margin_loan=decision.margin_loan_before,
        margin_headroom=decision.margin_headroom_before,
        buying_power=decision.buying_power_before,
        covering_power=decision.covering_power_before,
        borrow_capacity=decision.borrow_capacity_before,
        locate_capacity=decision.locate_capacity_before,
        maintenance_requirement=decision.maintenance_requirement_before,
        maintenance_excess=decision.maintenance_excess_before,
        maintenance_target_excess=decision.maintenance_target_excess_before,
        max_maintenance_qty=decision.max_maintenance_qty,
        house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
    )


def _build_long_short_partial_fill_rejection(
    *,
    policy: Any,
    order: Order,
    next_bar: dict[str, object],
    filled_quantity: float,
    decision: LongShortAttemptDecision,
    house_maintenance_margin_buffer_ratio: float,
) -> OrderRejection:
    return policy._partial_fill_rejection(
        order=order,
        next_bar=next_bar,
        filled_quantity=filled_quantity,
        max_liquidity_qty=decision.max_liquidity_qty,
        max_cash_qty=decision.max_cash_qty,
        max_position_qty=decision.max_position_qty,
        max_borrow_qty=decision.max_borrow_qty,
        max_locate_qty=decision.max_locate_qty,
        max_maintenance_qty=decision.max_maintenance_qty,
        free_cash=decision.free_cash_before,
        held_short_proceeds=decision.held_short_proceeds_before,
        pending_proceeds=decision.pending_proceeds_before,
        intraday_credit_used=decision.intraday_credit_used_before,
        intraday_credit_headroom=decision.intraday_credit_headroom_before,
        margin_loan=decision.margin_loan_before,
        margin_headroom=decision.margin_headroom_before,
        buying_power=decision.buying_power_before,
        covering_power=decision.covering_power_before,
        maintenance_requirement=decision.maintenance_requirement_before,
        maintenance_excess=decision.maintenance_excess_before,
        house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
        maintenance_target_excess=decision.maintenance_target_excess_before,
    )


__all__ = [
    "NextBarAttemptContext",
    "prepare_next_bar_attempt_context",
    "reject_long_only_non_fill_attempt",
    "reject_long_only_unfilled_residual",
    "reject_long_short_non_fill_attempt",
    "reject_long_short_unfilled_residual",
    "reject_missing_next_bar_attempt",
    "reject_preflight_attempt",
    "should_defer_gtc_attempt",
]
