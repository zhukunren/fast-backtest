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


@dataclass(frozen=True, slots=True)
class ScoreWeightedSizingPolicy:
    """Allocate target weights proportionally to positive signal scores."""

    gross_weight: float = 1.0
    denominator: int | None = None
    score_floor: float = 0.0

    def __post_init__(self) -> None:
        if self.gross_weight <= 0:
            raise InvalidEngineRequestError("ScoreWeightedSizingPolicy.gross_weight must be positive.")
        if self.denominator is not None and self.denominator <= 0:
            raise InvalidEngineRequestError("ScoreWeightedSizingPolicy.denominator must be positive.")
        if self.score_floor < 0:
            raise InvalidEngineRequestError("ScoreWeightedSizingPolicy.score_floor must be non-negative.")

    def allocate(self, intents: Sequence[SignalIntent]) -> dict[str, float]:
        if not intents:
            return {}

        raw_scores = {
            intent.symbol: max(float(intent.score), float(self.score_floor))
            for intent in intents
        }
        total_score = sum(raw_scores.values())
        if total_score <= 0:
            return EqualWeightSizingPolicy(
                gross_weight=self.gross_weight,
                denominator=self.denominator,
            ).allocate(intents)

        active_weight = float(self.gross_weight)
        if self.denominator is not None:
            active_weight *= float(len(intents) / int(self.denominator))
        return {
            symbol: float(active_weight * score / total_score)
            for symbol, score in raw_scores.items()
        }


__all__ = ["EqualWeightSizingPolicy", "ScoreWeightedSizingPolicy"]
