"""PnL helpers for the minimal V2 accounting engine."""
from __future__ import annotations

from engine_v2.domain.enums import PositionSide
from typing import Iterable

from engine_v2.domain.positions import PositionLot

from .valuation import ClosePriceValuation


def calculate_unrealized_pnl(
    *,
    positions: Iterable[PositionLot],
    trade_date: str,
    market_data,
    valuation: ClosePriceValuation,
) -> float:
    total = 0.0
    for lot in positions:
        close_price = valuation.close_price(symbol=lot.symbol, trade_date=trade_date, market_data=market_data)
        if lot.side is PositionSide.SHORT:
            total += (float(lot.cost_basis) - close_price) * float(lot.quantity)
        else:
            total += (close_price - float(lot.cost_basis)) * float(lot.quantity)
    return float(total)


__all__ = ["calculate_unrealized_pnl"]
