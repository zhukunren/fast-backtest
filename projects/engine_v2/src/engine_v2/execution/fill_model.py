"""Fill-construction helpers for the minimal V2 execution simulator."""
from __future__ import annotations

from engine_v2.domain.fills import Fill
from engine_v2.domain.orders import Order


def build_fill(
    *,
    order: Order,
    quantity: float,
    fill_date: str,
    fill_id: str | None = None,
    fill_price: float,
    gross_amount: float,
    fees: float,
    slippage: float,
    taxes: float,
    metadata: dict[str, object] | None = None,
) -> Fill:
    return Fill(
        fill_id=fill_id or f"{order.order_id}:fill",
        order_id=order.order_id,
        trade_date=fill_date,
        symbol=order.symbol,
        side=order.side,
        quantity=quantity,
        price=fill_price,
        gross_amount=gross_amount,
        fees=fees,
        slippage=slippage,
        taxes=taxes,
        metadata=metadata or {},
    )


__all__ = ["build_fill"]
