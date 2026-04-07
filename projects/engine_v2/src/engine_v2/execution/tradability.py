"""Tradability checks for the minimal V2 execution simulator."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from engine_v2.domain.enums import ExecutionSide


@dataclass(frozen=True, slots=True)
class TradabilityGuard:
    """Reject bars that are not tradable for the requested side."""

    volume_col: str = "volume"
    halted_col: str | None = "is_suspended"
    buy_limit_col: str | None = "is_limit_up"
    sell_limit_col: str | None = "is_limit_down"

    def rejection_reason(self, *, side: ExecutionSide, bar: dict[str, Any]) -> str | None:
        volume = bar.get(self.volume_col)
        if volume is not None:
            try:
                if float(volume) <= 0:
                    return "no_volume"
            except (TypeError, ValueError):
                return "bad_volume"

        if self.halted_col and _is_truthy(bar.get(self.halted_col)):
            return "halted"
        is_buy_side = side in {ExecutionSide.BUY, ExecutionSide.BUY_TO_COVER}
        is_sell_side = side in {ExecutionSide.SELL, ExecutionSide.SHORT_SELL}
        if is_buy_side and self.buy_limit_col and _is_truthy(bar.get(self.buy_limit_col)):
            return "limit_up"
        if is_sell_side and self.sell_limit_col and _is_truthy(bar.get(self.sell_limit_col)):
            return "limit_down"
        return None


def _is_truthy(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    text = str(value).strip().lower()
    return text in {"1", "true", "yes", "y"}


__all__ = ["TradabilityGuard"]
