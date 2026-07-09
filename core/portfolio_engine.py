from __future__ import annotations

VALID_PORTFOLIO_ENGINES = ("legacy", "slot", "slot_broker", "broker", "fixed_rebalance")
SLOT_LIKE_PORTFOLIO_ENGINES = ("slot", "slot_broker")
LEDGER_PORTFOLIO_ENGINES = ("broker", "slot_broker", "fixed_rebalance")


def normalize_portfolio_engine(value: object) -> str:
    return str(value or "").strip().lower() or "legacy"


def is_slot_like_portfolio_engine(value: object) -> bool:
    return normalize_portfolio_engine(value) in SLOT_LIKE_PORTFOLIO_ENGINES


def is_broker_portfolio_engine(value: object) -> bool:
    return normalize_portfolio_engine(value) == "broker"


def is_fixed_rebalance_portfolio_engine(value: object) -> bool:
    return normalize_portfolio_engine(value) == "fixed_rebalance"


def is_ledger_portfolio_engine(value: object) -> bool:
    return normalize_portfolio_engine(value) in LEDGER_PORTFOLIO_ENGINES


__all__ = [
    "LEDGER_PORTFOLIO_ENGINES",
    "SLOT_LIKE_PORTFOLIO_ENGINES",
    "VALID_PORTFOLIO_ENGINES",
    "is_broker_portfolio_engine",
    "is_fixed_rebalance_portfolio_engine",
    "is_ledger_portfolio_engine",
    "is_slot_like_portfolio_engine",
    "normalize_portfolio_engine",
]
