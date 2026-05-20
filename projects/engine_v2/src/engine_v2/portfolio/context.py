"""Portfolio construction context for Engine V2."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Mapping

from engine_v2.domain.cashflow import PendingCashBucket
from engine_v2.domain.positions import PositionLot

if TYPE_CHECKING:
    from engine_v2.api.models import RunSpec
    from engine_v2.data.bundle import MarketDataBundle


@dataclass(frozen=True, slots=True)
class PortfolioContext:
    run_spec: "RunSpec"
    market_data: "MarketDataBundle"
    existing_positions: tuple[PositionLot, ...] = ()
    cash: float | None = None
    pending_proceeds: tuple[PendingCashBucket, ...] = ()
    margin_headroom: float | None = None
    margin_debt: float = 0.0
    metadata: Mapping[str, Any] = field(default_factory=dict)
    equity: float | None = None
