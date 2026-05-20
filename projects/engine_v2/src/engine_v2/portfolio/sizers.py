"""Position-sizing helpers for the first V2 portfolio implementation."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from engine_v2.core.errors import InvalidEngineRequestError
from engine_v2.domain.intents import SignalIntent


@dataclass(frozen=True, slots=True)
class EqualWeightSizingPolicy:
    """Allocate an equal target weight to each selected symbol."""

    gross_weight: float = 1.0
    denominator: int | None = None

    def __post_init__(self) -> None:
        if self.gross_weight <= 0:
            raise InvalidEngineRequestError("EqualWeightSizingPolicy.gross_weight must be positive.")
        if self.denominator is not None and self.denominator <= 0:
            raise InvalidEngineRequestError("EqualWeightSizingPolicy.denominator must be positive.")

    def allocate(self, intents: Sequence[SignalIntent]) -> dict[str, float]:
        if not intents:
            return {}

        denominator = int(self.denominator) if self.denominator is not None else len(intents)
        weight = float(self.gross_weight / denominator)
        return {intent.symbol: weight for intent in intents}


__all__ = ["EqualWeightSizingPolicy"]
