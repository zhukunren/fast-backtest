"""Explicit observation and decision timing semantics."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class TimeSemantics:
    observation_time: str = "close"
    decision_time: str = "next_open"
    price_adjustment: str = "unadjusted"

    def __post_init__(self) -> None:
        for name in ("observation_time", "decision_time", "price_adjustment"):
            if not str(getattr(self, name)).strip():
                raise ValueError(f"{name} is required")

    def to_dict(self) -> dict[str, str]:
        return {
            "observation_time": self.observation_time,
            "decision_time": self.decision_time,
            "price_adjustment": self.price_adjustment,
        }


__all__ = ["TimeSemantics"]
