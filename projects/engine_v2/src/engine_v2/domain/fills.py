"""Fill contract for the Engine V2 execution layer."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from .enums import ExecutionSide


def _require_text(name: str, value: str) -> str:
    if not value.strip():
        raise ValueError(f"{name} must be non-empty.")
    return value


@dataclass(frozen=True, slots=True)
class Fill:
    fill_id: str
    order_id: str
    trade_date: str
    symbol: str
    side: ExecutionSide
    quantity: float
    price: float
    gross_amount: float
    fees: float = 0.0
    slippage: float = 0.0
    taxes: float = 0.0
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _require_text("Fill.fill_id", self.fill_id)
        _require_text("Fill.order_id", self.order_id)
        _require_text("Fill.trade_date", self.trade_date)
        _require_text("Fill.symbol", self.symbol)
        if self.quantity <= 0:
            raise ValueError("Fill.quantity must be positive.")
        if self.price < 0:
            raise ValueError("Fill.price must be non-negative.")

    @property
    def total_cost(self) -> float:
        return float(self.fees + self.slippage + self.taxes)
