"""Tax models for the minimal V2 execution simulator."""
from __future__ import annotations

from dataclasses import dataclass

from engine_v2.domain.enums import ExecutionSide


@dataclass(frozen=True, slots=True)
class SellOnlyPercentageTaxModel:
    """Apply a sell-side only tax such as CN stamp duty."""

    rate: float = 0.0

    def estimate(self, *, side: ExecutionSide, notional: float) -> float:
        if side in {ExecutionSide.SELL, ExecutionSide.SHORT_SELL}:
            return float(max(0.0, notional * self.rate))
        return 0.0


__all__ = ["SellOnlyPercentageTaxModel"]
