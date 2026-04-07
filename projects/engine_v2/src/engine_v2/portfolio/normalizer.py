"""Intent normalization helpers for the first V2 portfolio policy."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from engine_v2.api.errors import InvalidEngineRequestError
from engine_v2.domain.enums import IntentSide
from engine_v2.domain.intents import IntentLike, SignalIntent


@dataclass(frozen=True, slots=True)
class IntentNormalizer:
    """Normalize and validate the minimal long-only SignalIntent stream."""

    def normalize(self, intents: Sequence[IntentLike]) -> tuple[SignalIntent, ...]:
        normalized: list[SignalIntent] = []
        for intent in intents:
            if not isinstance(intent, SignalIntent):
                raise InvalidEngineRequestError(
                    "Phase 4 portfolio policy only supports SignalIntent inputs."
                )
            if intent.side not in {IntentSide.LONG, IntentSide.EXIT_LONG}:
                raise InvalidEngineRequestError(
                    "Phase 4 portfolio policy only supports long/exit_long intents."
                )
            normalized.append(intent)

        return tuple(sorted(normalized, key=lambda item: (item.trade_date, item.symbol, item.side.value)))


__all__ = ["IntentNormalizer"]
