"""Order contract for the Engine V2 execution layer."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from .enums import ExecutionSide, OrderType, TimeInForce


def _require_text(name: str, value: str) -> str:
    if not value.strip():
        raise ValueError(f"{name} must be non-empty.")
    return value


def _optional_text(name: str, value: str | None) -> str | None:
    if value is None:
        return None
    return _require_text(name, value)


@dataclass(frozen=True, slots=True)
class Order:
    order_id: str
    trade_date: str
    symbol: str
    side: ExecutionSide
    quantity: float
    order_type: OrderType = OrderType.MARKET
    tif: TimeInForce = TimeInForce.DAY
    limit_price: float | None = None
    cancel_target_order_id: str | None = None
    replace_target_order_id: str | None = None
    modify_target_order_id: str | None = None
    reason: str = ""
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _require_text("Order.order_id", self.order_id)
        _require_text("Order.trade_date", self.trade_date)
        _require_text("Order.symbol", self.symbol)
        cancel_target_order_id = _optional_text("Order.cancel_target_order_id", self.cancel_target_order_id)
        replace_target_order_id = _optional_text("Order.replace_target_order_id", self.replace_target_order_id)
        modify_target_order_id = _optional_text("Order.modify_target_order_id", self.modify_target_order_id)
        target_count = sum(
            1
            for item in (
                cancel_target_order_id,
                replace_target_order_id,
                modify_target_order_id,
            )
            if item is not None
        )
        if target_count > 1:
            raise ValueError(
                "Order.cancel_target_order_id, Order.replace_target_order_id, and Order.modify_target_order_id are mutually exclusive."
            )
        is_cancel_request = cancel_target_order_id is not None
        is_modify_request = modify_target_order_id is not None
        if self.quantity < 0:
            raise ValueError("Order.quantity must be non-negative.")
        if is_cancel_request:
            if self.quantity != 0:
                raise ValueError("Cancel requests must use Order.quantity=0.")
            if self.order_type is not OrderType.MARKET:
                raise ValueError("Cancel requests currently require Order.order_type=MARKET.")
            if self.tif is not TimeInForce.DAY:
                raise ValueError("Cancel requests currently require Order.tif=DAY.")
        elif self.quantity <= 0:
            raise ValueError("Order.quantity must be positive.")
        if self.limit_price is not None and self.limit_price <= 0:
            raise ValueError("Order.limit_price must be positive when provided.")
        if self.order_type is OrderType.LIMIT and self.limit_price is None:
            raise ValueError("Order.limit_price must be provided for limit orders.")
        if self.order_type is not OrderType.LIMIT and self.limit_price is not None:
            raise ValueError("Order.limit_price is only supported for limit orders.")
        if is_cancel_request and self.limit_price is not None:
            raise ValueError("Cancel requests do not support Order.limit_price.")
        if self.tif is TimeInForce.GTC and self.order_type is not OrderType.LIMIT:
            raise ValueError("Order.tif=GTC currently requires Order.order_type=LIMIT.")
        if replace_target_order_id is not None and self.quantity <= 0:
            raise ValueError("Replace requests must keep a positive executable quantity.")
        if is_modify_request:
            if self.order_type is not OrderType.LIMIT:
                raise ValueError("Modify requests currently require Order.order_type=LIMIT.")
            if self.tif is not TimeInForce.GTC:
                raise ValueError("Modify requests currently require Order.tif=GTC.")
            if self.limit_price is None:
                raise ValueError("Modify requests must provide Order.limit_price.")
