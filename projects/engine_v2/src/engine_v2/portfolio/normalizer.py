"""Intent normalization helpers for the first V2 portfolio policy."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from engine_v2.core.errors import InvalidEngineRequestError
from engine_v2.domain.enums import IntentSide
from engine_v2.domain.intents import IntentLike, SignalIntent


@dataclass(frozen=True, slots=True)
class IntentNormalizer:
    """Normalize and validate a constrained SignalIntent stream."""

    allowed_sides: frozenset[IntentSide] = frozenset((IntentSide.LONG, IntentSide.EXIT_LONG))

    def normalize(self, intents: Sequence[IntentLike]) -> tuple[SignalIntent, ...]:
        normalized: list[SignalIntent] = []
        for intent in intents:
            if not isinstance(intent, SignalIntent):
                raise InvalidEngineRequestError(
                    "Phase 4 portfolio policy only supports SignalIntent inputs."
                )
            if intent.side not in self.allowed_sides:
                raise InvalidEngineRequestError(
                    "Portfolio policy received an unsupported SignalIntent side."
                )
            normalized.append(intent)

        return tuple(sorted(normalized, key=lambda item: (item.trade_date, item.symbol, item.side.value)))


__all__ = ["IntentNormalizer"]
