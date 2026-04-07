"""Ledger-level accounting helpers for Engine V2."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class CashLedger:
    cash: float
    blocked_cash: float = 0.0
    pending_proceeds: float = 0.0
    intraday_credit_used: float = 0.0
    intraday_credit_headroom: float = 0.0
    margin_loan: float = 0.0
    margin_headroom: float = 0.0
    accrued_fees: float = 0.0

    @property
    def available_cash(self) -> float:
        return float(self.cash - self.blocked_cash)

    @property
    def buying_power(self) -> float:
        return float(self.available_cash + self.pending_proceeds + self.intraday_credit_headroom + self.margin_headroom)


@dataclass(frozen=True, slots=True)
class LedgerTotals:
    realized_pnl: float = 0.0
    unrealized_pnl: float = 0.0
    gross_exposure: float = 0.0
    net_exposure: float = 0.0
    equity: float = 0.0
