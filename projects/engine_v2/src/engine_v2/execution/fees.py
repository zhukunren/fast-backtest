"""Fee models for the minimal V2 execution simulator."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PercentageFeeModel:
    """Simple notional-based commission model."""

    rate: float = 0.0

    def estimate(self, *, notional: float) -> float:
        return float(max(0.0, notional * self.rate))


__all__ = ["PercentageFeeModel"]
