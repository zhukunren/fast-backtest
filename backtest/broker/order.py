from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Optional

from ..ledger_contracts import (
    DailySnapshot,
    FillEvent,
    OrderIntent,
    RejectEvent,
)


Side = Literal["buy", "sell"]
OrderStatus = Literal["new", "filled", "rejected", "skipped"]


@dataclass
class Order:
    order_id: str
    trade_date: str
    stock_code: str
    side: Side
    qty: int
    price: float
    status: OrderStatus
    reason: str = ""
    requested_qty: Optional[int] = None
    filled_qty: Optional[int] = None
    remaining_qty: Optional[int] = None
    source: str = "strategy"
    exec_price_type: str = ""
    note: str = ""

    def __post_init__(self) -> None:
        requested = int(self.qty if self.requested_qty is None else self.requested_qty)
        filled_default = requested if self.status == "filled" else 0
        filled = int(filled_default if self.filled_qty is None else self.filled_qty)
        remaining = requested - filled if self.remaining_qty is None else int(self.remaining_qty)
        if requested < 0 or filled < 0 or remaining < 0 or filled + remaining != requested:
            raise ValueError(
                "order requested_qty/filled_qty/remaining_qty must be non-negative "
                "and additive"
            )
        self.qty = requested
        self.requested_qty = requested
        self.filled_qty = filled
        self.remaining_qty = remaining

    def to_intent(self) -> OrderIntent:
        return OrderIntent(
            order_id=self.order_id,
            trade_date=self.trade_date,
            stock_code=self.stock_code,
            side=self.side,
            requested_qty=int(self.requested_qty or 0),
            price=self.price,
            status=self.status,
            filled_qty=int(self.filled_qty or 0),
            remaining_qty=int(self.remaining_qty or 0),
            reason=self.reason,
            source=self.source,
            exec_price_type=self.exec_price_type,
            note=self.note,
        )


@dataclass
class Fill:
    order_id: str
    trade_date: str
    stock_code: str
    side: Side
    qty: int
    price: float
    commission: float
    stamp_tax: float
    slippage_cost: float
    total_cost: float
    cash_delta: float
    note: str = ""
    requested_qty: Optional[int] = None
    raw_price: Optional[float] = None
    source: str = "strategy"
    exec_price_type: str = ""

    def __post_init__(self) -> None:
        requested = int(self.qty if self.requested_qty is None else self.requested_qty)
        if int(self.qty) <= 0 or requested < int(self.qty):
            raise ValueError("fill qty must be positive and cannot exceed requested_qty")
        self.qty = int(self.qty)
        self.requested_qty = requested

    def to_event(self) -> FillEvent:
        return FillEvent(
            order_id=self.order_id,
            trade_date=self.trade_date,
            stock_code=self.stock_code,
            side=self.side,
            qty=int(self.qty),
            price=float(self.price),
            commission=float(self.commission),
            stamp_tax=float(self.stamp_tax),
            slippage_cost=float(self.slippage_cost),
            total_cost=float(self.total_cost),
            cash_delta=float(self.cash_delta),
            requested_qty=int(self.requested_qty or self.qty),
            source=self.source,
            exec_price_type=self.exec_price_type,
            note=self.note,
        )


@dataclass
class Position:
    stock_code: str
    qty: int
    avg_cost: float
    last_price: float
    last_date: Optional[str] = None


__all__ = [
    "DailySnapshot",
    "Fill",
    "FillEvent",
    "Order",
    "OrderIntent",
    "OrderStatus",
    "Position",
    "RejectEvent",
    "Side",
]
