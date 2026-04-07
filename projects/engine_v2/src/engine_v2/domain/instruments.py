"""Instrument identifiers and metadata for Engine V2."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class InstrumentId:
    symbol: str
    venue: str | None = None

    def __post_init__(self) -> None:
        if not self.symbol.strip():
            raise ValueError("InstrumentId.symbol must be non-empty.")


@dataclass(frozen=True, slots=True)
class InstrumentMeta:
    instrument: InstrumentId
    asset_type: str = "equity"
    currency: str = "CNY"
    multiplier: float = 1.0

    def __post_init__(self) -> None:
        if self.multiplier <= 0:
            raise ValueError("InstrumentMeta.multiplier must be positive.")
