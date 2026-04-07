"""Position-sizing helpers for the first V2 portfolio implementation."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from engine_v2.api.errors import InvalidEngineRequestError
from engine_v2.domain.intents import SignalIntent


@dataclass(frozen=True, slots=True)
class EqualWeightSizingPolicy:
    """Allocate an equal target weight to each selected symbol."""

    gross_weight: float = 1.0

    def __post_init__(self) -> None:
        if self.gross_weight <= 0:
            raise InvalidEngineRequestError("EqualWeightSizingPolicy.gross_weight must be positive.")

    def allocate(self, intents: Sequence[SignalIntent]) -> dict[str, float]:
        if not intents:
            return {}

        weight = float(self.gross_weight / len(intents))
        return {intent.symbol: weight for intent in intents}


__all__ = ["EqualWeightSizingPolicy"]
