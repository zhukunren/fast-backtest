"""Slippage models for the minimal V2 execution simulator."""
from __future__ import annotations

from dataclasses import dataclass

from engine_v2.domain.enums import ExecutionSide


@dataclass(frozen=True, slots=True)
class BpsSlippageModel:
    """Apply symmetric bps slippage around the reference price."""

    bps: float = 0.0

    def apply(self, *, side: ExecutionSide, reference_price: float, quantity: float) -> tuple[float, float]:
        rate = float(self.bps / 10_000.0)
        if side is ExecutionSide.BUY:
            fill_price = reference_price * (1.0 + rate)
        elif side is ExecutionSide.SELL:
            fill_price = reference_price * (1.0 - rate)
        else:
            fill_price = reference_price

        slippage_amount = abs(fill_price - reference_price) * quantity
        return float(fill_price), float(slippage_amount)


__all__ = ["BpsSlippageModel"]
