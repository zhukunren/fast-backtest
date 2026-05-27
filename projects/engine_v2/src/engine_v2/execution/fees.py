"""Fee models for the minimal V2 execution simulator."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PercentageFeeModel:
    """Simple notional-based commission model."""

    rate: float = 0.0
    min_fee: float = 0.0

    def estimate(self, *, notional: float) -> float:
        if notional <= 0:
            return 0.0
        variable_fee = float(max(0.0, notional * self.rate))
        return float(max(variable_fee, self.min_fee))


__all__ = ["PercentageFeeModel"]
