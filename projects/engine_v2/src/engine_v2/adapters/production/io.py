"""Production-style in-memory IO adapter helpers for Engine V2."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

import pandas as pd

from engine_v2.core.errors import InvalidEngineRequestError
from engine_v2.data.calendar import ProductionCalendarSnapshot, build_production_calendar_snapshot
from engine_v2.data.providers import (
    ProductionMarketDataSnapshot,
    ProductionMarketDataSource,
    build_production_market_data_snapshot,
)


@dataclass(frozen=True, slots=True)
class ProductionIOSourceConfig:
    """Normalized source payloads consumed by the production IO adapter."""

    price_frames: Mapping[str, pd.DataFrame]
    trade_dates: Sequence[Any]
    session_rows: Sequence[Mapping[str, Any]] = ()
    tradability_rows: Sequence[Mapping[str, Any]] = ()
    corporate_action_rows: Sequence[Mapping[str, Any]] = ()
    benchmark_values: Any | None = None
    universe_metadata: Mapping[str, Any] = field(default_factory=dict)
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ProductionIOBundle:
    """Bundled production IO outputs consumed by the production runtime."""

    market_data_snapshot: ProductionMarketDataSnapshot
    calendar_snapshot: ProductionCalendarSnapshot

    def to_manifest(self) -> dict[str, Any]:
        return {
            "market_data": self.market_data_snapshot.to_manifest(),
            "calendar": self.calendar_snapshot.to_manifest(),
        }


def load_production_io_bundle(config: ProductionIOSourceConfig) -> ProductionIOBundle:
    if not config.price_frames:
        raise InvalidEngineRequestError("Production IO config requires non-empty price_frames.")
    if not config.trade_dates:
        raise InvalidEngineRequestError("Production IO config requires non-empty trade_dates.")

    calendar_snapshot = build_production_calendar_snapshot(
        trade_dates=config.trade_dates,
        session_rows=config.session_rows,
        tradability_rows=config.tradability_rows,
        corporate_action_rows=config.corporate_action_rows,
        metadata=config.metadata,
    )
    market_data_snapshot = build_production_market_data_snapshot(
        ProductionMarketDataSource(
            price_frames=config.price_frames,
            trade_dates=calendar_snapshot.trade_dates,
            benchmark_values=config.benchmark_values,
            universe_metadata=config.universe_metadata,
            corporate_action_rows=calendar_snapshot.corporate_action_rows,
            metadata=config.metadata,
        )
    )
    return ProductionIOBundle(
        market_data_snapshot=market_data_snapshot,
        calendar_snapshot=calendar_snapshot,
    )


__all__ = [
    "ProductionIOBundle",
    "ProductionIOSourceConfig",
    "load_production_io_bundle",
]
