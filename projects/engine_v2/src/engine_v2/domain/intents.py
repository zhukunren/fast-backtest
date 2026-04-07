"""Intent objects emitted by Engine V2 strategies."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, TypeAlias

from .enums import IntentSide


def _require_text(name: str, value: str) -> str:
    if not value.strip():
        raise ValueError(f"{name} must be non-empty.")
    return value


@dataclass(frozen=True, slots=True)
class SignalIntent:
    trade_date: str
    symbol: str
    side: IntentSide
    score: float
    strength: float | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _require_text("SignalIntent.trade_date", self.trade_date)
        _require_text("SignalIntent.symbol", self.symbol)


@dataclass(frozen=True, slots=True)
class TargetIntent:
    trade_date: str
    symbol: str
    target_weight: float
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _require_text("TargetIntent.trade_date", self.trade_date)
        _require_text("TargetIntent.symbol", self.symbol)


IntentLike: TypeAlias = SignalIntent | TargetIntent
