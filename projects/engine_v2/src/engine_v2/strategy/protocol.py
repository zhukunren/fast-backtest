"""Strategy protocol for the Engine V2 contract skeleton."""
from __future__ import annotations

from typing import Protocol, Sequence, TYPE_CHECKING

from engine_v2.domain.intents import IntentLike

if TYPE_CHECKING:
    from engine_v2.api.models import RunSpec
    from engine_v2.data.bundle import MarketDataBundle


class Strategy(Protocol):
    """Generate normalized intents for a backtest request."""

    def generate_intents(
        self,
        *,
        run_spec: "RunSpec",
        market_data: "MarketDataBundle",
    ) -> Sequence[IntentLike]: ...
