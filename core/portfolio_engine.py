from __future__ import annotations

PORTFOLIO_ENGINE_IDS = ("legacy", "slot", "slot_broker", "broker", "fixed_rebalance")


def normalize_portfolio_engine(value: object) -> str:
    return str(value or "").strip().lower() or "legacy"


def is_fixed_rebalance_portfolio_engine(value: object) -> bool:
    return normalize_portfolio_engine(value) == "fixed_rebalance"


__all__ = [
    "PORTFOLIO_ENGINE_IDS",
    "is_fixed_rebalance_portfolio_engine",
    "normalize_portfolio_engine",
]
