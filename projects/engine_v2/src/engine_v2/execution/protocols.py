"""Execution policy protocol for Engine V2."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, Sequence, TYPE_CHECKING

from engine_v2.domain.events import OrderEvent
from engine_v2.domain.fills import Fill
from engine_v2.domain.orders import Order
from engine_v2.domain.rejections import OrderRejection

if TYPE_CHECKING:
    from engine_v2.api.models import RunSpec
    from engine_v2.data.bundle import MarketDataBundle


@dataclass(frozen=True, slots=True)
class ExecutionResult:
    """Normalized output of the execution stage."""

    fills: tuple[Fill, ...] = ()
    events: tuple[OrderEvent, ...] = ()
    rejections: tuple[OrderRejection, ...] = ()


class ExecutionPolicy(Protocol):
    """Convert orders into fills against market data."""

    def simulate(
        self,
        *,
        orders: Sequence[Order],
        market_data: "MarketDataBundle",
        run_spec: "RunSpec",
    ) -> ExecutionResult | Sequence[Fill]: ...


__all__ = ["ExecutionPolicy", "ExecutionResult"]
