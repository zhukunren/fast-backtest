"""Position lot contract for Engine V2 accounting."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from .enums import PositionSide


def _require_text(name: str, value: str) -> str:
    if not value.strip():
        raise ValueError(f"{name} must be non-empty.")
    return value


@dataclass(frozen=True, slots=True)
class PositionLot:
    symbol: str
    side: PositionSide
    open_date: str
    quantity: float
    cost_basis: float
    borrow_daily_rate: float = 0.0
    financing_cost: float = 0.0
    borrow_cost: float = 0.0
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _require_text("PositionLot.symbol", self.symbol)
        _require_text("PositionLot.open_date", self.open_date)
        if self.quantity <= 0:
            raise ValueError("PositionLot.quantity must be positive.")
        if self.borrow_daily_rate < 0:
            raise ValueError("PositionLot.borrow_daily_rate must be non-negative.")

    @property
    def signed_quantity(self) -> float:
        return self.quantity if self.side is PositionSide.LONG else -self.quantity
