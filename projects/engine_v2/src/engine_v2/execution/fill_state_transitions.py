"""Shared post-fill state transition helpers for next-open execution policies."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

from engine_v2.domain.cashflow import PendingCashBucket, pending_cash_total
from engine_v2.domain.fills import Fill
from engine_v2.domain.orders import Order
from engine_v2.domain.positions import PositionLot

from .attempt_orchestration import _AttemptRuntimeState
from .borrow import total_covering_power
from .fill_model import build_fill
from .long_short_borrow_locate import _short_position_quantity
from .margin import (
    maintenance_margin_excess_threshold,
    remaining_intraday_credit_headroom,
    remaining_margin_headroom,
    total_buying_power,
)


@dataclass(frozen=True, slots=True)
class LongOnlyFillTransition:
    fill: Fill
    settled_cash: float
    pending_proceeds: tuple[PendingCashBucket, ...]
    open_positions: dict[str, float]
    intraday_credit_used: float
    margin_loan: float
    remaining_liquidity_after: float
    lineage_filled_quantity_after: float
    lineage_remaining_quantity_after: float


@dataclass(frozen=True, slots=True)
class LongShortFillTransition:
    fill: Fill
    free_cash: float
    held_short_proceeds: float
    pending_proceeds: tuple[PendingCashBucket, ...]
    open_long_positions: dict[str, float]
    open_short_lots: dict[str, tuple[PositionLot, ...]]
    intraday_credit_used: float
    margin_loan: float
    remaining_liquidity_after: float
    borrow_capacity_after: float
    locate_capacity_after: float
    lineage_filled_quantity_after: float
    lineage_remaining_quantity_after: float


def _record_lineage_fill(
    *,
    policy: Any,
    runtime_state: _AttemptRuntimeState,
    original_order: Order,
    fill_quantity: float,
    fill_metadata: dict[str, object],
) -> tuple[float, float]:
    runtime_state.filled_quantity_by_order_id[original_order.order_id] = float(
        runtime_state.filled_quantity_by_order_id.get(original_order.order_id, 0.0) + fill_quantity
    )
    lineage_filled_quantity_after = policy._lineage_filled_quantity_total(
        order=original_order,
        filled_quantity_by_order_id=runtime_state.filled_quantity_by_order_id,
    )
    lineage_remaining_quantity_after = max(0.0, float(original_order.quantity - lineage_filled_quantity_after))
    fill_metadata["lineage_filled_quantity_after"] = float(lineage_filled_quantity_after)
    fill_metadata["lineage_remaining_quantity_after"] = float(lineage_remaining_quantity_after)
    return float(lineage_filled_quantity_after), float(lineage_remaining_quantity_after)


def apply_long_only_fill_transition(
    *,
    policy: Any,
    runtime_state: _AttemptRuntimeState,
    original_order: Order,
    order: Order,
    attempt: Any,
    next_bar: dict[str, object],
    market_data,
    priced_execution: Any,
    fill_quantity: float,
    fill_metadata: dict[str, object],
    settled_cash: float,
    pending_proceeds: tuple[PendingCashBucket, ...],
    open_positions: dict[str, float],
    intraday_credit_used: float,
    intraday_credit_limit: float,
    margin_loan: float,
    max_margin_loan: float,
    calendar_trade_dates: Sequence[str],
    settlement_lag: int,
    remaining_liquidity_before: float,
    liquidity_key: tuple[str, str, str],
    remaining_liquidity_by_bar: dict[tuple[str, str, str], float],
    long_maintenance_margin_ratio: float,
    house_maintenance_margin_buffer_ratio: float,
) -> LongOnlyFillTransition:
    lineage_filled_quantity_after, lineage_remaining_quantity_after = _record_lineage_fill(
        policy=policy,
        runtime_state=runtime_state,
        original_order=original_order,
        fill_quantity=fill_quantity,
        fill_metadata=fill_metadata,
    )
    settled_cash, pending_proceeds, open_positions, intraday_credit_used, margin_loan = policy._apply_fill_to_state(
        side=order.side,
        symbol=order.symbol,
        execution_date=str(next_bar["trade_date"]),
        fill_quantity=fill_quantity,
        gross_amount=priced_execution.gross_amount,
        fees=priced_execution.fees,
        taxes=priced_execution.taxes,
        settled_cash=settled_cash,
        pending_proceeds=pending_proceeds,
        open_positions=open_positions,
        intraday_credit_used=intraday_credit_used,
        intraday_credit_limit=intraday_credit_limit,
        margin_loan=margin_loan,
        max_margin_loan=max_margin_loan,
        trade_dates=calendar_trade_dates,
        settlement_lag=settlement_lag,
    )
    remaining_liquidity_after = policy._consume_bar_liquidity(
        remaining_liquidity=remaining_liquidity_before,
        consumed_quantity=fill_quantity,
    )
    remaining_liquidity_by_bar[liquidity_key] = remaining_liquidity_after
    fill_metadata["settled_cash_after"] = float(settled_cash)
    fill_metadata["pending_proceeds_after"] = float(pending_cash_total(pending_proceeds))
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
        settled_cash=settled_cash,
        buckets=pending_proceeds,
        intraday_credit_used=intraday_credit_used,
        intraday_credit_limit=intraday_credit_limit,
        margin_loan=margin_loan,
        max_margin_loan=max_margin_loan,
    )
    maintenance_requirement_after, maintenance_excess_after = policy._maintenance_margin_state(
        cash_balance=settled_cash,
        pending_proceeds=pending_proceeds,
        margin_loan=margin_loan,
        open_long_positions=open_positions,
        open_short_positions={},
        trade_date=str(next_bar["trade_date"]),
        market_data=market_data,
        long_maintenance_margin_ratio=long_maintenance_margin_ratio,
        short_maintenance_margin_ratio=0.0,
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
    fill_metadata["position_quantity_after"] = float(open_positions.get(order.symbol, 0.0))
    fill = build_fill(
        order=order,
        quantity=fill_quantity,
        fill_date=str(next_bar["trade_date"]),
        fill_id=policy._build_fill_id(order=original_order, attempt=attempt),
        fill_price=priced_execution.average_fill_price,
        gross_amount=priced_execution.gross_amount,
        fees=priced_execution.fees,
        slippage=priced_execution.slippage,
        taxes=priced_execution.taxes,
        metadata=fill_metadata,
    )
    return LongOnlyFillTransition(
        fill=fill,
        settled_cash=float(settled_cash),
        pending_proceeds=pending_proceeds,
        open_positions=open_positions,
        intraday_credit_used=float(intraday_credit_used),
        margin_loan=float(margin_loan),
        remaining_liquidity_after=float(remaining_liquidity_after),
        lineage_filled_quantity_after=lineage_filled_quantity_after,
        lineage_remaining_quantity_after=lineage_remaining_quantity_after,
    )


def apply_long_short_fill_transition(
    *,
    policy: Any,
    runtime_state: _AttemptRuntimeState,
    original_order: Order,
    order: Order,
    attempt: Any,
    next_bar: dict[str, object],
    market_data,
    priced_execution: Any,
    fill_quantity: float,
    fill_metadata: dict[str, object],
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
    remaining_liquidity_before: float,
    liquidity_key: tuple[str, str, str],
    remaining_liquidity_by_bar: dict[tuple[str, str, str], float],
    borrow_capacity_before: float,
    remaining_borrow_by_bar: dict[tuple[str, str], float],
    long_maintenance_margin_ratio: float,
    short_maintenance_margin_ratio: float,
    house_maintenance_margin_buffer_ratio: float,
) -> LongShortFillTransition:
    lineage_filled_quantity_after, lineage_remaining_quantity_after = _record_lineage_fill(
        policy=policy,
        runtime_state=runtime_state,
        original_order=original_order,
        fill_quantity=fill_quantity,
        fill_metadata=fill_metadata,
    )
    provisional_fill = build_fill(
        order=order,
        quantity=fill_quantity,
        fill_date=str(next_bar["trade_date"]),
        fill_id=policy._build_fill_id(order=original_order, attempt=attempt),
        fill_price=priced_execution.average_fill_price,
        gross_amount=priced_execution.gross_amount,
        fees=priced_execution.fees,
        slippage=priced_execution.slippage,
        taxes=priced_execution.taxes,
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
    ) = policy._apply_fill_to_state(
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
    remaining_liquidity_after = policy._consume_bar_liquidity(
        remaining_liquidity=remaining_liquidity_before,
        consumed_quantity=fill_quantity,
    )
    remaining_liquidity_by_bar[liquidity_key] = remaining_liquidity_after
    borrow_capacity_after = policy._consume_borrow_capacity(
        order=order,
        borrow_key=liquidity_key,
        borrow_capacity_before=borrow_capacity_before,
        consumed_quantity=fill_quantity,
        remaining_borrow_by_bar=remaining_borrow_by_bar,
    )
    locate_capacity_after = policy._locate_capacity_after_fill(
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
    maintenance_requirement_after, maintenance_excess_after = policy._maintenance_margin_state(
        cash_balance=free_cash + held_short_proceeds,
        pending_proceeds=pending_proceeds,
        margin_loan=margin_loan,
        open_long_positions=open_long_positions,
        open_short_positions=policy._short_positions_by_symbol(open_short_lots),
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
    fill_metadata["short_position_quantity_after"] = float(_short_position_quantity(open_short_lots.get(order.symbol, ())))
    fill = build_fill(
        order=order,
        quantity=fill_quantity,
        fill_date=str(next_bar["trade_date"]),
        fill_id=policy._build_fill_id(order=original_order, attempt=attempt),
        fill_price=priced_execution.average_fill_price,
        gross_amount=priced_execution.gross_amount,
        fees=priced_execution.fees,
        slippage=priced_execution.slippage,
        taxes=priced_execution.taxes,
        metadata=fill_metadata,
    )
    return LongShortFillTransition(
        fill=fill,
        free_cash=float(free_cash),
        held_short_proceeds=float(held_short_proceeds),
        pending_proceeds=pending_proceeds,
        open_long_positions=open_long_positions,
        open_short_lots=open_short_lots,
        intraday_credit_used=float(intraday_credit_used),
        margin_loan=float(margin_loan),
        remaining_liquidity_after=float(remaining_liquidity_after),
        borrow_capacity_after=float(borrow_capacity_after),
        locate_capacity_after=float(locate_capacity_after),
        lineage_filled_quantity_after=lineage_filled_quantity_after,
        lineage_remaining_quantity_after=lineage_remaining_quantity_after,
    )


__all__ = [
    "LongOnlyFillTransition",
    "LongShortFillTransition",
    "apply_long_only_fill_transition",
    "apply_long_short_fill_transition",
]
