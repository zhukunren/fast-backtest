"""Data bundle contracts for Engine V2."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping


@dataclass(frozen=True, slots=True)
class TradingCalendar:
    trade_dates: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class PricePanel:
    frames: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class UniverseInfo:
    symbols: tuple[str, ...] = ()
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class BenchmarkSeries:
    values: Any | None = None


@dataclass(frozen=True, slots=True)
class CorporateActions:
    events: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class MarketDataBundle:
    prices: PricePanel = field(default_factory=PricePanel)
    calendar: TradingCalendar = field(default_factory=TradingCalendar)
    universe_info: UniverseInfo | None = None
    benchmark: BenchmarkSeries | None = None
    corporate_actions: CorporateActions | None = None
