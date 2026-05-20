"""Production-style market-data provider helpers for Engine V2."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

import pandas as pd

from engine_v2.core.errors import InvalidEngineRequestError
from engine_v2.data.bundle import (
    BenchmarkSeries,
    CorporateActions,
    MarketDataBundle,
    PricePanel,
    TradingCalendar,
    UniverseInfo,
)


def _normalize_trade_dates(values: Sequence[Any]) -> tuple[str, ...]:
    if not values:
        raise InvalidEngineRequestError("Trading calendar source must provide at least one trade_date.")
    dates = pd.to_datetime(list(values), errors="raise")
    ordered = sorted({pd.Timestamp(value).strftime("%Y-%m-%d") for value in dates}, key=str.casefold)
    return tuple(ordered)


def _normalize_price_frame(*, symbol: str, frame: pd.DataFrame) -> pd.DataFrame:
    if "trade_date" not in frame.columns:
        raise InvalidEngineRequestError(f"Price frame for symbol={symbol!r} missing 'trade_date'.")
    normalized = frame.copy()
    normalized["trade_date"] = pd.to_datetime(normalized["trade_date"], errors="raise")
    normalized = normalized.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    normalized["trade_date"] = normalized["trade_date"].dt.strftime("%Y-%m-%d")
    return normalized


def _normalize_corporate_action_rows(rows: Sequence[Mapping[str, Any]]) -> tuple[dict[str, Any], ...]:
    normalized: list[dict[str, Any]] = []
    for index, row in enumerate(rows, start=1):
        symbol = str(row.get("symbol", "")).strip()
        action_type = str(row.get("action_type", "")).strip()
        effective_date_raw = row.get("effective_date")
        if not symbol:
            raise InvalidEngineRequestError(f"Corporate action row {index} missing symbol.")
        if not action_type:
            raise InvalidEngineRequestError(f"Corporate action row {index} missing action_type.")
        if effective_date_raw is None or str(effective_date_raw).strip() == "":
            raise InvalidEngineRequestError(f"Corporate action row {index} missing effective_date.")
        effective_date = pd.Timestamp(effective_date_raw).strftime("%Y-%m-%d")
        payload = {str(key): value for key, value in row.items()}
        payload["symbol"] = symbol
        payload["action_type"] = action_type
        payload["effective_date"] = effective_date
        normalized.append(payload)
    normalized.sort(
        key=lambda item: (
            str(item["effective_date"]),
            str(item["symbol"]),
            str(item["action_type"]),
        )
    )
    return tuple(normalized)


@dataclass(frozen=True, slots=True)
class ProductionMarketDataSource:
    """Raw source payloads used to construct a production-style market-data bundle."""

    price_frames: Mapping[str, pd.DataFrame]
    trade_dates: Sequence[Any]
    benchmark_values: Any | None = None
    universe_metadata: Mapping[str, Any] = field(default_factory=dict)
    corporate_action_rows: Sequence[Mapping[str, Any]] = ()
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ProductionMarketDataSnapshot:
    """Normalized production-style market-data snapshot used by the runtime."""

    market_data: MarketDataBundle
    symbol_count: int
    trade_date_count: int
    corporate_action_count: int
    metadata: Mapping[str, Any]

    def to_manifest(self) -> dict[str, Any]:
        return {
            "symbol_count": self.symbol_count,
            "trade_date_count": self.trade_date_count,
            "corporate_action_count": self.corporate_action_count,
            "metadata_keys": sorted((str(key) for key in self.metadata), key=str.casefold),
        }


def build_production_market_data_snapshot(
    source: ProductionMarketDataSource,
) -> ProductionMarketDataSnapshot:
    if not source.price_frames:
        raise InvalidEngineRequestError("ProductionMarketDataSource.price_frames must be non-empty.")

    normalized_frames = {
        str(symbol): _normalize_price_frame(symbol=str(symbol), frame=frame)
        for symbol, frame in sorted(source.price_frames.items(), key=lambda item: str(item[0]).casefold())
    }
    trade_dates = _normalize_trade_dates(source.trade_dates)
    corporate_action_rows = _normalize_corporate_action_rows(source.corporate_action_rows)
    market_data = MarketDataBundle(
        prices=PricePanel(frames=normalized_frames),
        calendar=TradingCalendar(trade_dates=trade_dates),
        universe_info=UniverseInfo(
            symbols=tuple(sorted(normalized_frames, key=str.casefold)),
            metadata=dict(source.universe_metadata),
        ),
        benchmark=BenchmarkSeries(values=source.benchmark_values),
        corporate_actions=CorporateActions(
            events={
                "rows": corporate_action_rows,
                "by_symbol": {
                    symbol: tuple(row for row in corporate_action_rows if row["symbol"] == symbol)
                    for symbol in sorted(normalized_frames, key=str.casefold)
                },
            }
        ),
    )
    return ProductionMarketDataSnapshot(
        market_data=market_data,
        symbol_count=len(normalized_frames),
        trade_date_count=len(trade_dates),
        corporate_action_count=len(corporate_action_rows),
        metadata=dict(source.metadata),
    )


__all__ = [
    "ProductionMarketDataSnapshot",
    "ProductionMarketDataSource",
    "build_production_market_data_snapshot",
]
