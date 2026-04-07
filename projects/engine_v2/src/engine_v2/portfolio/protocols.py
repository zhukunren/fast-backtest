"""Portfolio policy protocol for Engine V2."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, Sequence

from engine_v2.domain.intents import IntentLike
from engine_v2.domain.orders import Order
from engine_v2.domain.rejections import OrderRejection

from .context import PortfolioContext


@dataclass(frozen=True, slots=True)
class PortfolioBuildResult:
    """Normalized output of the portfolio-construction stage."""

    orders: tuple[Order, ...] = ()
    rejections: tuple[OrderRejection, ...] = ()


class PortfolioPolicy(Protocol):
    """Build normalized order requests from strategy intents."""

    def build_orders(
        self,
        *,
        intents: Sequence[IntentLike],
        context: PortfolioContext,
    ) -> PortfolioBuildResult | Sequence[Order]: ...


__all__ = ["PortfolioBuildResult", "PortfolioPolicy"]
