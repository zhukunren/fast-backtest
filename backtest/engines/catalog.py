"""Static composition root for the five supported V1 engines."""
from __future__ import annotations

from core.exceptions import DataValidationError
from core.portfolio_engine import PORTFOLIO_ENGINE_IDS

from .contracts import PortfolioEngine

ENGINE_IDS = PORTFOLIO_ENGINE_IDS


def compose_engine(engine_id: object) -> PortfolioEngine:
    normalized = str(engine_id or "").strip().lower() or "legacy"
    if normalized in {"legacy", "slot", "slot_broker"}:
        from .vectorized import VectorizedPreset

        return VectorizedPreset(normalized)
    if normalized == "broker":
        from .broker import BrokerPreset

        return BrokerPreset()
    if normalized == "fixed_rebalance":
        from .rebalance import FixedRebalancePreset

        return FixedRebalancePreset()
    raise DataValidationError(
        f"unsupported portfolio engine {normalized!r}; expected one of {ENGINE_IDS}"
    )


__all__ = ["ENGINE_IDS", "compose_engine"]
