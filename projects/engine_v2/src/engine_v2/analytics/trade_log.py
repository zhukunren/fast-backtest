"""Trade-log helpers for the minimal V2 analytics layer."""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from engine_v2.domain.fills import Fill


def build_trade_log(fills: Sequence[Fill]) -> tuple[dict[str, Any], ...]:
    rows = []
    for fill in fills:
        rows.append(
            {
                "fill_id": fill.fill_id,
                "order_id": fill.order_id,
                "trade_date": fill.trade_date,
                "symbol": fill.symbol,
                "side": fill.side.value,
                "quantity": float(fill.quantity),
                "price": float(fill.price),
                "gross_amount": float(fill.gross_amount),
                "fees": float(fill.fees),
                "taxes": float(fill.taxes),
                "metadata": dict(fill.metadata),
            }
        )
    return tuple(rows)


__all__ = ["build_trade_log"]
