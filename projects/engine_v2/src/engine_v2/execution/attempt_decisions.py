"""Attempt-level quantity cap and fill metadata helpers for execution policies."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

from engine_v2.domain.cashflow import PendingCashBucket, pending_cash_total
from engine_v2.domain.enums import ExecutionSide, ExecutionTiming, OrderType
from engine_v2.domain.orders import Order
from engine_v2.domain.positions import PositionLot

from .borrow import allocate_short_borrow_rate_tiers, total_covering_power
from .long_short_borrow_locate import _effective_short_borrow_daily_rate, _short_position_quantity
from .margin import (
    maintenance_margin_excess_threshold,
    remaining_intraday_credit_headroom,
    remaining_margin_headroom,
    total_buying_power,
)


@dataclass(frozen=True, slots=True)
class LongOnlyAttemptDecision:
    fill_quantity: float
    max_liquidity_qty: float
    max_cash_qty: float
    max_position_qty: float
    max_maintenance_qty: float
    settled_cash_before: float
    pending_proceeds_before: float
    intraday_credit_used_before: float
    intraday_credit_headroom_before: float
    margin_loan_before: float
    margin_headroom_before: float
    buying_power_before: float
    maintenance_requirement_before: float
    maintenance_excess_before: float
    maintenance_target_excess_before: float


@dataclass(frozen=True, slots=True)
class LongShortAttemptDecision:
    fill_quantity: float
    max_liquidity_qty: float
    max_cash_qty: float
    max_position_qty: float
    max_borrow_qty: float
    max_locate_qty: float
    max_maintenance_qty: float
    total_cash_before: float
    free_cash_before: float
    pending_proceeds_before: float
    held_short_proceeds_before: float
    intraday_credit_used_before: float
    intraday_credit_headroom_before: float
    margin_loan_before: float
    margin_headroom_before: float
    buying_power_before: float
    covering_power_before: float
    maintenance_requirement_before: float
    maintenance_excess_before: float
    maintenance_target_excess_before: float
    borrow_capacity_before: float
    locate_capacity_before: float


@dataclass(frozen=True, slots=True)
class ShortBorrowRateMetadata:
    allocations: tuple[dict[str, object], ...] | None
    effective_daily_rate: float | None


def decide_long_only_attempt_quantity(
    *,
    policy: Any,
    order: Order,
    next_bar: dict[str, object],
    market_data,
    remaining_liquidity_before: float,
    settled_cash: float,
    pending_proceeds: tuple[PendingCashBucket, ...],
    open_positions: dict[str, float],
    intraday_credit_used: float,
    intraday_credit_limit: float,
    margin_loan: float,
    max_margin_loan: float,
    calendar_trade_dates: Sequence[str],
    settlement_lag: int,
    long_maintenance_margin_ratio: float,
    house_maintenance_margin_buffer_ratio: float,
) -> LongOnlyAttemptDecision:
    settled_cash_before = float(settled_cash)
    pending_proceeds_before = float(pending_cash_total(pending_proceeds))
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
        settled_cash=settled_cash_before,
        buckets=pending_proceeds,
        intraday_credit_used=intraday_credit_used_before,
        intraday_credit_limit=intraday_credit_limit,
        margin_loan=margin_loan_before,
        max_margin_loan=max_margin_loan,
    )
    maintenance_requirement_before, maintenance_excess_before = policy._maintenance_margin_state(
        cash_balance=settled_cash_before,
        pending_proceeds=pending_proceeds,
        margin_loan=margin_loan_before,
        open_long_positions=open_positions,
        open_short_positions={},
        trade_date=str(next_bar["trade_date"]),
        market_data=market_data,
        long_maintenance_margin_ratio=long_maintenance_margin_ratio,
        short_maintenance_margin_ratio=0.0,
    )
    maintenance_target_excess_before = maintenance_margin_excess_threshold(
        maintenance_requirement=maintenance_requirement_before,
        buffer_ratio=house_maintenance_margin_buffer_ratio,
    )
    max_liquidity_qty = policy._max_liquidity_quantity(
        side=order.side,
        bar=next_bar,
        requested_quantity=order.quantity,
        remaining_liquidity=remaining_liquidity_before,
        limit_price=order.limit_price if order.order_type is OrderType.LIMIT else None,
    )
    max_cash_qty = (
        policy._max_affordable_quantity_from_depth(
            side=order.side,
            symbol=order.symbol,
            bar=next_bar,
            remaining_liquidity=remaining_liquidity_before,
            buying_power=buying_power_before,
            limit_price=order.limit_price if order.order_type is OrderType.LIMIT else None,
        )
        if order.side is ExecutionSide.BUY
        else float(order.quantity)
    )
    max_position_qty = float(open_positions.get(order.symbol, 0.0)) if order.side is ExecutionSide.SELL else float(order.quantity)
    max_maintenance_qty = policy._max_maintenance_quantity(
        order=order,
        execution_date=str(next_bar["trade_date"]),
        market_data=market_data,
        bar=next_bar,
        remaining_liquidity=remaining_liquidity_before,
        upper_bound=min(float(order.quantity), max_liquidity_qty, max_cash_qty, max_position_qty),
        settled_cash=settled_cash,
        pending_proceeds=pending_proceeds,
        open_positions=open_positions,
        intraday_credit_used=intraday_credit_used,
        intraday_credit_limit=intraday_credit_limit,
        margin_loan=margin_loan,
        max_margin_loan=max_margin_loan,
        trade_dates=calendar_trade_dates,
        settlement_lag=settlement_lag,
        long_maintenance_margin_ratio=long_maintenance_margin_ratio,
        house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
    )
    fill_quantity = min(float(order.quantity), max_liquidity_qty, max_cash_qty, max_position_qty, max_maintenance_qty)
    fill_quantity = policy._normalize_fill_quantity(fill_quantity)
    return LongOnlyAttemptDecision(
        fill_quantity=float(fill_quantity),
        max_liquidity_qty=float(max_liquidity_qty),
        max_cash_qty=float(max_cash_qty),
        max_position_qty=float(max_position_qty),
        max_maintenance_qty=float(max_maintenance_qty),
        settled_cash_before=settled_cash_before,
        pending_proceeds_before=pending_proceeds_before,
        intraday_credit_used_before=intraday_credit_used_before,
        intraday_credit_headroom_before=float(intraday_credit_headroom_before),
        margin_loan_before=margin_loan_before,
        margin_headroom_before=float(margin_headroom_before),
        buying_power_before=float(buying_power_before),
        maintenance_requirement_before=float(maintenance_requirement_before),
        maintenance_excess_before=float(maintenance_excess_before),
        maintenance_target_excess_before=float(maintenance_target_excess_before),
    )


def decide_long_short_attempt_quantity(
    *,
    policy: Any,
    order: Order,
    next_bar: dict[str, object],
    market_data,
    remaining_liquidity_before: float,
    liquidity_key: tuple[str, str, str],
    remaining_borrow_by_bar: dict[tuple[str, str], float],
    free_cash: float,
    held_short_proceeds: float,
    pending_proceeds: tuple[PendingCashBucket, ...],
    open_long_positions: dict[str, float],
    open_short_lots: dict[str, tuple[PositionLot, ...]],
    intraday_credit_used: float,
    intraday_credit_limit: float,
    margin_loan: float,
    max_margin_loan: float,
    calendar_trade_dates: Sequence[str],
    settlement_lag: int,
    long_maintenance_margin_ratio: float,
    short_maintenance_margin_ratio: float,
    house_maintenance_margin_buffer_ratio: float,
) -> LongShortAttemptDecision:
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
    maintenance_requirement_before, maintenance_excess_before = policy._maintenance_margin_state(
        cash_balance=free_cash_before + held_short_proceeds_before,
        pending_proceeds=pending_proceeds,
        margin_loan=margin_loan_before,
        open_long_positions=open_long_positions,
        open_short_positions=policy._short_positions_by_symbol(open_short_lots),
        trade_date=str(next_bar["trade_date"]),
        market_data=market_data,
        long_maintenance_margin_ratio=long_maintenance_margin_ratio,
        short_maintenance_margin_ratio=short_maintenance_margin_ratio,
    )
    maintenance_target_excess_before = maintenance_margin_excess_threshold(
        maintenance_requirement=maintenance_requirement_before,
        buffer_ratio=house_maintenance_margin_buffer_ratio,
    )
    max_liquidity_qty = policy._max_liquidity_quantity(
        side=order.side,
        bar=next_bar,
        requested_quantity=order.quantity,
        remaining_liquidity=remaining_liquidity_before,
        limit_price=order.limit_price if order.order_type is OrderType.LIMIT else None,
    )
    borrow_capacity_before = policy._borrow_capacity_before_order(
        order=order,
        next_bar=next_bar,
        borrow_key=liquidity_key,
        remaining_borrow_by_bar=remaining_borrow_by_bar,
    )
    max_borrow_qty = float(order.quantity) if borrow_capacity_before == float("inf") else float(borrow_capacity_before)
    locate_capacity_before = policy._locate_capacity_before_order(
        order=order,
        next_bar=next_bar,
        open_short_lots=open_short_lots,
    )
    max_locate_qty = float(order.quantity) if locate_capacity_before == float("inf") else float(locate_capacity_before)
    if order.side is ExecutionSide.BUY:
        max_cash_qty = policy._max_affordable_quantity_from_depth(
            side=order.side,
            symbol=order.symbol,
            bar=next_bar,
            remaining_liquidity=remaining_liquidity_before,
            buying_power=buying_power_before,
            limit_price=order.limit_price if order.order_type is OrderType.LIMIT else None,
        )
    elif order.side is ExecutionSide.BUY_TO_COVER:
        max_cash_qty = policy._max_affordable_quantity_from_depth(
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
    max_maintenance_qty = policy._max_maintenance_quantity(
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
    fill_quantity = policy._normalize_fill_quantity(fill_quantity)
    return LongShortAttemptDecision(
        fill_quantity=float(fill_quantity),
        max_liquidity_qty=float(max_liquidity_qty),
        max_cash_qty=float(max_cash_qty),
        max_position_qty=float(max_position_qty),
        max_borrow_qty=float(max_borrow_qty),
        max_locate_qty=float(max_locate_qty),
        max_maintenance_qty=float(max_maintenance_qty),
        total_cash_before=total_cash_before,
        free_cash_before=free_cash_before,
        pending_proceeds_before=pending_proceeds_before,
        held_short_proceeds_before=held_short_proceeds_before,
        intraday_credit_used_before=intraday_credit_used_before,
        intraday_credit_headroom_before=float(intraday_credit_headroom_before),
        margin_loan_before=margin_loan_before,
        margin_headroom_before=float(margin_headroom_before),
        buying_power_before=float(buying_power_before),
        covering_power_before=float(covering_power_before),
        maintenance_requirement_before=float(maintenance_requirement_before),
        maintenance_excess_before=float(maintenance_excess_before),
        maintenance_target_excess_before=float(maintenance_target_excess_before),
        borrow_capacity_before=float(borrow_capacity_before),
        locate_capacity_before=float(locate_capacity_before),
    )


def build_long_only_fill_metadata(
    *,
    attempt_metadata: dict[str, object],
    order: Order,
    run_execution_timing: ExecutionTiming,
    decision: LongOnlyAttemptDecision,
    priced_execution: Any,
    remaining_liquidity_before: float,
    liquidity_pool: str,
    house_maintenance_margin_buffer_ratio: float,
) -> dict[str, object]:
    return {
        **attempt_metadata,
        "requested_quantity": float(order.quantity),
        "filled_quantity": float(decision.fill_quantity),
        "unfilled_quantity": float(order.quantity - decision.fill_quantity),
        "partial_fill": bool(decision.fill_quantity < float(order.quantity)),
        "reference_open": priced_execution.reference_price,
        "execution_timing": str(attempt_metadata.get("order_execution_timing", run_execution_timing.value)),
        "available_cash_before": decision.settled_cash_before,
        "settled_cash_before": decision.settled_cash_before,
        "pending_proceeds_before": decision.pending_proceeds_before,
        "intraday_credit_used_before": decision.intraday_credit_used_before,
        "intraday_credit_headroom_before": decision.intraday_credit_headroom_before,
        "margin_loan_before": decision.margin_loan_before,
        "margin_headroom_before": decision.margin_headroom_before,
        "buying_power_before": decision.buying_power_before,
        "maintenance_margin_requirement_before": decision.maintenance_requirement_before,
        "maintenance_margin_excess_before": decision.maintenance_excess_before,
        "maintenance_margin_target_excess_before": decision.maintenance_target_excess_before,
        "house_maintenance_margin_buffer_ratio": house_maintenance_margin_buffer_ratio,
        "bar_liquidity_before": None if remaining_liquidity_before == float("inf") else float(remaining_liquidity_before),
        "liquidity_pool": liquidity_pool,
        "depth_levels_consumed": priced_execution.consumed_levels,
        "depth_level_count_consumed": int(len(priced_execution.consumed_levels)),
        "source": "long_only_next_open_execution",
    }


def build_long_short_borrow_rate_metadata(
    *,
    order: Order,
    fill_quantity: float,
    open_short_lots: dict[str, tuple[PositionLot, ...]],
    short_borrow_rate_tiers: Sequence[tuple[float, float]],
    short_borrow_daily_rate: float,
) -> ShortBorrowRateMetadata:
    if order.side is not ExecutionSide.SHORT_SELL:
        return ShortBorrowRateMetadata(allocations=None, effective_daily_rate=None)
    allocations = allocate_short_borrow_rate_tiers(
        existing_short_quantity=float(_short_position_quantity(open_short_lots.get(order.symbol, ()))),
        short_quantity=float(fill_quantity),
        rate_tiers=short_borrow_rate_tiers,
        default_daily_rate=short_borrow_daily_rate,
    )
    return ShortBorrowRateMetadata(
        allocations=allocations,
        effective_daily_rate=float(_effective_short_borrow_daily_rate(allocations)),
    )


def build_long_short_fill_metadata(
    *,
    attempt_metadata: dict[str, object],
    order: Order,
    run_execution_timing: ExecutionTiming,
    decision: LongShortAttemptDecision,
    priced_execution: Any,
    remaining_liquidity_before: float,
    liquidity_pool: str,
    open_long_positions: dict[str, float],
    open_short_lots: dict[str, tuple[PositionLot, ...]],
    borrow_rate_metadata: ShortBorrowRateMetadata,
    short_borrow_daily_rate: float,
    house_maintenance_margin_buffer_ratio: float,
) -> dict[str, object]:
    fill_metadata = {
        **attempt_metadata,
        "requested_quantity": float(order.quantity),
        "filled_quantity": float(decision.fill_quantity),
        "unfilled_quantity": float(order.quantity - decision.fill_quantity),
        "partial_fill": bool(decision.fill_quantity < float(order.quantity)),
        "reference_open": priced_execution.reference_price,
        "execution_timing": str(attempt_metadata.get("order_execution_timing", run_execution_timing.value)),
        "cash_before": decision.total_cash_before,
        "available_cash_before": decision.free_cash_before,
        "settled_cash_before": decision.free_cash_before,
        "pending_proceeds_before": decision.pending_proceeds_before,
        "held_short_proceeds_before": decision.held_short_proceeds_before,
        "intraday_credit_used_before": decision.intraday_credit_used_before,
        "intraday_credit_headroom_before": decision.intraday_credit_headroom_before,
        "margin_loan_before": decision.margin_loan_before,
        "margin_headroom_before": decision.margin_headroom_before,
        "buying_power_before": decision.buying_power_before,
        "covering_power_before": decision.covering_power_before,
        "maintenance_margin_requirement_before": decision.maintenance_requirement_before,
        "maintenance_margin_excess_before": decision.maintenance_excess_before,
        "maintenance_margin_target_excess_before": decision.maintenance_target_excess_before,
        "house_maintenance_margin_buffer_ratio": house_maintenance_margin_buffer_ratio,
        "bar_liquidity_before": None if remaining_liquidity_before == float("inf") else float(remaining_liquidity_before),
        "liquidity_pool": liquidity_pool,
        "borrow_capacity_before": (
            None if decision.borrow_capacity_before == float("inf") else float(decision.borrow_capacity_before)
        ),
        "locate_capacity_before": (
            None if decision.locate_capacity_before == float("inf") else float(decision.locate_capacity_before)
        ),
        "position_quantity_before": float(open_long_positions.get(order.symbol, 0.0)),
        "short_position_quantity_before": float(_short_position_quantity(open_short_lots.get(order.symbol, ()))),
        "depth_levels_consumed": priced_execution.consumed_levels,
        "depth_level_count_consumed": int(len(priced_execution.consumed_levels)),
        "source": "long_short_next_open_execution",
    }
    if borrow_rate_metadata.allocations is not None:
        fill_metadata["borrow_rate_tier_allocations"] = borrow_rate_metadata.allocations
        fill_metadata["short_borrow_daily_rate"] = float(short_borrow_daily_rate)
        fill_metadata["short_borrow_daily_rate_effective"] = float(borrow_rate_metadata.effective_daily_rate)
    return fill_metadata


__all__ = [
    "LongOnlyAttemptDecision",
    "LongShortAttemptDecision",
    "ShortBorrowRateMetadata",
    "build_long_only_fill_metadata",
    "build_long_short_borrow_rate_metadata",
    "build_long_short_fill_metadata",
    "decide_long_only_attempt_quantity",
    "decide_long_short_attempt_quantity",
]
