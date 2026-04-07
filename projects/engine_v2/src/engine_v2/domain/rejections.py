"""Structured rejection records for V2 portfolio/execution stages."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from .enums import ExecutionSide


def _require_text(name: str, value: str) -> str:
    if not value.strip():
        raise ValueError(f"{name} must be non-empty.")
    return value


@dataclass(frozen=True, slots=True)
class OrderRejection:
    rejection_id: str
    order_id: str
    stage: str
    trade_date: str
    symbol: str
    side: ExecutionSide
    requested_quantity: float
    reason_code: str
    message: str = ""
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _require_text("OrderRejection.rejection_id", self.rejection_id)
        _require_text("OrderRejection.order_id", self.order_id)
        _require_text("OrderRejection.stage", self.stage)
        _require_text("OrderRejection.trade_date", self.trade_date)
        _require_text("OrderRejection.symbol", self.symbol)
        _require_text("OrderRejection.reason_code", self.reason_code)
        if self.requested_quantity < 0:
            raise ValueError("OrderRejection.requested_quantity must be non-negative.")


__all__ = ["OrderRejection"]
