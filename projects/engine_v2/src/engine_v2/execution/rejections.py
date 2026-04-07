"""Helpers for structured execution-stage rejections."""
from __future__ import annotations

from engine_v2.domain.orders import Order
from engine_v2.domain.rejections import OrderRejection


def build_execution_rejection(
    *,
    order: Order,
    reason_code: str,
    message: str = "",
    metadata: dict[str, object] | None = None,
) -> OrderRejection:
    return OrderRejection(
        rejection_id=f"{order.order_id}:rejected:{reason_code}",
        order_id=order.order_id,
        stage="execution",
        trade_date=order.trade_date,
        symbol=order.symbol,
        side=order.side,
        requested_quantity=float(order.quantity),
        reason_code=reason_code,
        message=message,
        metadata=metadata or {},
    )


__all__ = ["build_execution_rejection"]
