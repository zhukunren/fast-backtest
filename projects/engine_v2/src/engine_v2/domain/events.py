"""Structured order lifecycle events for Engine V2."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from .enums import ExecutionSide


def _require_text(name: str, value: str) -> str:
    if not value.strip():
        raise ValueError(f"{name} must be non-empty.")
    return value


@dataclass(frozen=True, slots=True)
class OrderEvent:
    event_id: str
    order_id: str
    trade_date: str
    symbol: str
    side: ExecutionSide
    event_type: str
    message: str = ""
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _require_text("OrderEvent.event_id", self.event_id)
        _require_text("OrderEvent.order_id", self.order_id)
        _require_text("OrderEvent.trade_date", self.trade_date)
        _require_text("OrderEvent.symbol", self.symbol)
        _require_text("OrderEvent.event_type", self.event_type)


__all__ = ["OrderEvent"]
