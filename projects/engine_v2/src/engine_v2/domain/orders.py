"""Order contract for the Engine V2 execution layer."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from .enums import ExecutionSide, OrderType, TimeInForce


def _require_text(name: str, value: str) -> str:
    if not value.strip():
        raise ValueError(f"{name} must be non-empty.")
    return value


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
    reason: str = ""
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _require_text("Order.order_id", self.order_id)
        _require_text("Order.trade_date", self.trade_date)
        _require_text("Order.symbol", self.symbol)
        if self.quantity <= 0:
            raise ValueError("Order.quantity must be positive.")
        if self.limit_price is not None and self.limit_price <= 0:
            raise ValueError("Order.limit_price must be positive when provided.")
        if self.order_type is OrderType.LIMIT and self.limit_price is None:
            raise ValueError("Order.limit_price must be provided for limit orders.")
        if self.order_type is not OrderType.LIMIT and self.limit_price is not None:
            raise ValueError("Order.limit_price is only supported for limit orders.")
        if self.tif is TimeInForce.GTC and self.order_type is not OrderType.LIMIT:
            raise ValueError("Order.tif=GTC currently requires Order.order_type=LIMIT.")
