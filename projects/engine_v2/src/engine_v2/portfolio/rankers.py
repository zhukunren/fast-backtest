"""Ranking policies for the first V2 portfolio implementation."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from engine_v2.core.errors import InvalidEngineRequestError
from engine_v2.domain.enums import IntentSide
from engine_v2.domain.intents import SignalIntent


@dataclass(frozen=True, slots=True)
class TopNRankPolicy:
    """Keep the highest-score long intents for a trade date."""

    top_n: int

    def __post_init__(self) -> None:
        if self.top_n <= 0:
            raise InvalidEngineRequestError("TopNRankPolicy.top_n must be positive.")

    def select(self, intents: Sequence[SignalIntent]) -> tuple[SignalIntent, ...]:
        candidates = [intent for intent in intents if intent.side is IntentSide.LONG]
        ranked = sorted(candidates, key=lambda item: (-item.score, item.symbol))
        return tuple(ranked[: self.top_n])


__all__ = ["TopNRankPolicy"]
