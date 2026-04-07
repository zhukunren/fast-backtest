"""Order-event helpers for the Engine V2 analytics layer."""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from engine_v2.domain.events import OrderEvent


def build_order_events(events: Sequence[OrderEvent]) -> tuple[dict[str, Any], ...]:
    rows = []
    for event in events:
        rows.append(
            {
                "event_id": event.event_id,
                "order_id": event.order_id,
                "trade_date": event.trade_date,
                "symbol": event.symbol,
                "side": event.side.value,
                "event_type": event.event_type,
                "message": event.message,
                "metadata": dict(event.metadata),
            }
        )
    return tuple(rows)


__all__ = ["build_order_events"]
