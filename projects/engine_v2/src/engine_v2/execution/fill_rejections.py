"""Shared zero/partial fill rejection builders for execution policies."""
from __future__ import annotations

from dataclasses import dataclass

from engine_v2.domain.enums import ExecutionSide
from engine_v2.domain.orders import Order

from .rejections import build_execution_rejection


@dataclass(frozen=True, slots=True)
class _NextBarAttempt:
    order: Order
    next_bar: dict[str, object] | None
    execution_date: str | None
    attempt_index: int = 1
    attempt_count: int = 1
    candidate_trade_dates: tuple[str, ...] = ()
    is_final_attempt: bool = True


class _FillRejectionMetadataMixin:
    def _build_next_bar_attempt_metadata(
        self,
        *,
        order: Order,
        next_bar: dict[str, object],
    ) -> dict[str, object]:
        metadata = self._build_order_attempt_metadata(
            order=order,
            attempt=_NextBarAttempt(
                order=order,
                next_bar=next_bar,
                execution_date=str(next_bar["trade_date"]),
            ),
            attempt_quantity=float(order.quantity),
        )
        metadata["next_bar_trade_date"] = str(next_bar["trade_date"])
        return metadata


class LongOnlyFillRejectionMixin(_FillRejectionMetadataMixin):
    def _zero_fill_rejection(
        self,
        *,
        order: Order,
        next_bar: dict[str, object],
        max_liquidity_qty: float,
        max_cash_qty: float,
        max_position_qty: float,
        settled_cash: float,
        pending_proceeds: float,
        intraday_credit_used: float,
        intraday_credit_headroom: float,
        margin_loan: float,
        margin_headroom: float,
        buying_power: float,
        maintenance_requirement: float,
        maintenance_excess: float,
        maintenance_target_excess: float,
        max_maintenance_qty: float,
        house_maintenance_margin_buffer_ratio: float,
    ):
        common_metadata = self._build_next_bar_attempt_metadata(order=order, next_bar=next_bar)
        guard_metadata = {
            "max_liquidity_qty": max_liquidity_qty,
            "max_cash_qty": max_cash_qty,
            "max_position_qty": max_position_qty,
            "max_maintenance_qty": max_maintenance_qty,
            "available_cash_before": settled_cash,
            "settled_cash_before": settled_cash,
            "pending_proceeds_before": pending_proceeds,
            "intraday_credit_used_before": intraday_credit_used,
            "intraday_credit_headroom_before": intraday_credit_headroom,
            "margin_loan_before": margin_loan,
            "margin_headroom_before": margin_headroom,
            "buying_power_before": buying_power,
            "maintenance_margin_requirement_before": maintenance_requirement,
            "maintenance_margin_excess_before": maintenance_excess,
            "maintenance_margin_target_excess_before": maintenance_target_excess,
            "house_maintenance_margin_buffer_ratio": house_maintenance_margin_buffer_ratio,
        }
        if order.side is ExecutionSide.SELL and max_position_qty <= 0:
            return build_execution_rejection(
                order=order,
                reason_code="no_position",
                message="Sell order had no executable long position.",
                metadata={**common_metadata, **guard_metadata},
            )
        if max_liquidity_qty <= 0:
            return build_execution_rejection(
                order=order,
                reason_code="insufficient_liquidity",
                message="Next bar liquidity could not satisfy the minimum lot.",
                metadata={**common_metadata, **guard_metadata},
            )
        if order.side is ExecutionSide.BUY and max_maintenance_qty <= 0:
            return build_execution_rejection(
                order=order,
                reason_code="insufficient_maintenance_margin",
                message="Order would breach the configured maintenance margin requirement.",
                metadata={**common_metadata, **guard_metadata},
            )
        return build_execution_rejection(
            order=order,
            reason_code="insufficient_cash",
            message="Buying power could not fund the minimum executable lot.",
            metadata={**common_metadata, **guard_metadata},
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
        max_maintenance_qty: float,
        settled_cash: float,
        pending_proceeds: float,
        intraday_credit_used: float,
        intraday_credit_headroom: float,
        margin_loan: float,
        margin_headroom: float,
        buying_power: float,
        maintenance_requirement: float,
        maintenance_excess: float,
        house_maintenance_margin_buffer_ratio: float,
        maintenance_target_excess: float,
    ):
        if order.side is ExecutionSide.SELL and max_position_qty < float(order.quantity):
            reason_code = "partial_fill_position_limit"
            message = "Sell order exceeded available long position; remainder was rejected."
        elif max_liquidity_qty < float(order.quantity) and max_liquidity_qty <= max_cash_qty:
            reason_code = "partial_fill_volume_cap"
            message = "Order was partially filled due to next bar liquidity cap."
        elif order.side is ExecutionSide.BUY and max_maintenance_qty < float(order.quantity) and max_maintenance_qty <= max_cash_qty:
            reason_code = "partial_fill_maintenance_margin"
            message = "Order was partially filled due to the maintenance margin requirement."
        else:
            reason_code = "partial_fill_cash_limit"
            message = "Order was partially filled because buying power could not fund the full quantity."

        return build_execution_rejection(
            order=order,
            reason_code=reason_code,
            message=message,
            metadata={
                **self._build_next_bar_attempt_metadata(order=order, next_bar=next_bar),
                "filled_quantity": float(filled_quantity),
                "unfilled_quantity": float(order.quantity - filled_quantity),
                "max_liquidity_qty": max_liquidity_qty,
                "max_cash_qty": max_cash_qty,
                "max_position_qty": max_position_qty,
                "max_maintenance_qty": max_maintenance_qty,
                "available_cash_before": settled_cash,
                "settled_cash_before": settled_cash,
                "pending_proceeds_before": pending_proceeds,
                "intraday_credit_used_before": intraday_credit_used,
                "intraday_credit_headroom_before": intraday_credit_headroom,
                "margin_loan_before": margin_loan,
                "margin_headroom_before": margin_headroom,
                "buying_power_before": buying_power,
                "maintenance_margin_requirement_before": maintenance_requirement,
                "maintenance_margin_excess_before": maintenance_excess,
                "maintenance_margin_target_excess": maintenance_target_excess,
                "house_maintenance_margin_buffer_ratio": house_maintenance_margin_buffer_ratio,
            },
        )


class LongShortFillRejectionMixin(_FillRejectionMetadataMixin):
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
        common_metadata = self._build_next_bar_attempt_metadata(order=order, next_bar=next_bar)
        guard_metadata = {
            "max_liquidity_qty": max_liquidity_qty,
            "max_cash_qty": max_cash_qty,
            "max_position_qty": max_position_qty,
            "max_maintenance_qty": max_maintenance_qty,
            "borrow_capacity_before": borrow_capacity,
            "locate_capacity_before": locate_capacity,
            "available_cash_before": free_cash,
            "settled_cash_before": free_cash,
            "held_short_proceeds_before": held_short_proceeds,
            "pending_proceeds_before": pending_proceeds,
            "intraday_credit_used_before": intraday_credit_used,
            "intraday_credit_headroom_before": intraday_credit_headroom,
            "margin_loan_before": margin_loan,
            "margin_headroom_before": margin_headroom,
            "buying_power_before": buying_power,
            "covering_power_before": covering_power,
            "maintenance_margin_requirement_before": maintenance_requirement,
            "maintenance_margin_excess_before": maintenance_excess,
            "maintenance_margin_target_excess_before": maintenance_target_excess,
            "house_maintenance_margin_buffer_ratio": house_maintenance_margin_buffer_ratio,
        }
        if order.side is ExecutionSide.SELL and max_position_qty <= 0:
            return build_execution_rejection(
                order=order,
                reason_code="no_position",
                message="Sell order had no executable long position.",
                metadata={**common_metadata, **guard_metadata},
            )
        if order.side is ExecutionSide.BUY_TO_COVER and max_position_qty <= 0:
            return build_execution_rejection(
                order=order,
                reason_code="no_position",
                message="Buy-to-cover order had no executable short position.",
                metadata={**common_metadata, **guard_metadata},
            )
        if order.side is ExecutionSide.SHORT_SELL and borrow_capacity <= 0:
            return build_execution_rejection(
                order=order,
                reason_code="insufficient_borrow",
                message="Short-sell order had no borrow availability on the execution bar.",
                metadata={**common_metadata, **guard_metadata},
            )
        if order.side is ExecutionSide.SHORT_SELL and locate_capacity <= 0:
            return build_execution_rejection(
                order=order,
                reason_code="insufficient_locate",
                message="Short-sell order had no locate headroom on the execution bar.",
                metadata={**common_metadata, **guard_metadata},
            )
        if max_liquidity_qty <= 0:
            return build_execution_rejection(
                order=order,
                reason_code="insufficient_liquidity",
                message="Next bar liquidity could not satisfy the minimum lot.",
                metadata={**common_metadata, **guard_metadata},
            )
        if order.side is ExecutionSide.SHORT_SELL:
            return build_execution_rejection(
                order=order,
                reason_code="insufficient_liquidity",
                message="Short-sell order could not satisfy the minimum executable lot.",
                metadata={**common_metadata, **guard_metadata},
            )
        if order.side in {ExecutionSide.BUY, ExecutionSide.SHORT_SELL} and max_maintenance_qty <= 0:
            return build_execution_rejection(
                order=order,
                reason_code="insufficient_maintenance_margin",
                message="Order would breach the configured maintenance margin requirement.",
                metadata={**common_metadata, **guard_metadata},
            )
        return build_execution_rejection(
            order=order,
            reason_code="insufficient_cash",
            message="Account funding could not support the minimum executable lot.",
            metadata={**common_metadata, **guard_metadata},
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
        free_cash: float,
        held_short_proceeds: float,
        pending_proceeds: float,
        intraday_credit_used: float,
        intraday_credit_headroom: float,
        margin_loan: float,
        margin_headroom: float,
        buying_power: float,
        covering_power: float,
        maintenance_requirement: float,
        maintenance_excess: float,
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
                **self._build_next_bar_attempt_metadata(order=order, next_bar=next_bar),
                "filled_quantity": float(filled_quantity),
                "unfilled_quantity": float(order.quantity - filled_quantity),
                "max_liquidity_qty": max_liquidity_qty,
                "max_cash_qty": max_cash_qty,
                "max_position_qty": max_position_qty,
                "max_borrow_qty": max_borrow_qty,
                "max_locate_qty": max_locate_qty,
                "max_maintenance_qty": max_maintenance_qty,
                "available_cash_before": free_cash,
                "settled_cash_before": free_cash,
                "held_short_proceeds_before": held_short_proceeds,
                "pending_proceeds_before": pending_proceeds,
                "intraday_credit_used_before": intraday_credit_used,
                "intraday_credit_headroom_before": intraday_credit_headroom,
                "margin_loan_before": margin_loan,
                "margin_headroom_before": margin_headroom,
                "buying_power_before": buying_power,
                "covering_power_before": covering_power,
                "maintenance_margin_requirement_before": maintenance_requirement,
                "maintenance_margin_excess_before": maintenance_excess,
                "maintenance_margin_target_excess": maintenance_target_excess,
                "house_maintenance_margin_buffer_ratio": house_maintenance_margin_buffer_ratio,
            },
        )


__all__ = ["LongOnlyFillRejectionMixin", "LongShortFillRejectionMixin"]
