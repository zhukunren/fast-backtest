"""Configured run modes and portfolio engine identifiers."""

from __future__ import annotations

from enum import Enum


def normalize_portfolio_engine(value: object) -> str:
    """Normalize a configured portfolio engine identifier."""

    return str(value or "").strip().lower() or EngineId.LEGACY.value


class RunMode(str, Enum):
    """Backtest run modes."""

    CURVE = "curve"
    ASSESS = "assess"
    SINGLE = "single"

    def __str__(self) -> str:
        return self.value


class EngineId(str, Enum):
    """Portfolio engine identifiers."""

    LEGACY = "legacy"
    SLOT = "slot"
    SLOT_BROKER = "slot_broker"
    BROKER = "broker"
    FIXED_REBALANCE = "fixed_rebalance"
    TARGET_WEIGHT = "target_weight"

    def __str__(self) -> str:
        return self.value


__all__ = ["EngineId", "normalize_portfolio_engine", "RunMode"]
