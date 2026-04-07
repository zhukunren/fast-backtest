"""Daily snapshots produced by Engine V2 accounting."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class DailyLedgerSnapshot:
    trade_date: str
    cash: float
    market_value_long: float
    market_value_short: float
    gross_exposure: float
    net_exposure: float
    realized_pnl: float
    unrealized_pnl: float
    equity: float
    blocked_cash: float = 0.0
    available_cash: float | None = None
    pending_proceeds: float = 0.0
    intraday_credit_used: float = 0.0
    intraday_credit_headroom: float | None = None
    margin_loan: float = 0.0
    margin_headroom: float | None = None
    buying_power: float | None = None
    maintenance_margin_requirement: float = 0.0
    maintenance_margin_excess: float | None = None

    def __post_init__(self) -> None:
        if not self.trade_date.strip():
            raise ValueError("DailyLedgerSnapshot.trade_date must be non-empty.")
        blocked_cash = float(self.blocked_cash)
        if blocked_cash < 0:
            raise ValueError("DailyLedgerSnapshot.blocked_cash must be non-negative.")
        object.__setattr__(self, "blocked_cash", blocked_cash)
        if self.available_cash is None:
            object.__setattr__(self, "available_cash", float(self.cash - blocked_cash))
        else:
            object.__setattr__(self, "available_cash", float(self.available_cash))
        pending_proceeds = float(self.pending_proceeds)
        if pending_proceeds < 0:
            raise ValueError("DailyLedgerSnapshot.pending_proceeds must be non-negative.")
        object.__setattr__(self, "pending_proceeds", pending_proceeds)
        intraday_credit_used = float(self.intraday_credit_used)
        if intraday_credit_used < 0:
            raise ValueError("DailyLedgerSnapshot.intraday_credit_used must be non-negative.")
        object.__setattr__(self, "intraday_credit_used", intraday_credit_used)
        if self.intraday_credit_headroom is None:
            object.__setattr__(self, "intraday_credit_headroom", 0.0)
        else:
            object.__setattr__(self, "intraday_credit_headroom", float(self.intraday_credit_headroom))
        margin_loan = float(self.margin_loan)
        if margin_loan < 0:
            raise ValueError("DailyLedgerSnapshot.margin_loan must be non-negative.")
        object.__setattr__(self, "margin_loan", margin_loan)
        if self.margin_headroom is None:
            object.__setattr__(self, "margin_headroom", 0.0)
        else:
            object.__setattr__(self, "margin_headroom", float(self.margin_headroom))
        if self.buying_power is None:
            object.__setattr__(
                self,
                "buying_power",
                float(self.available_cash + pending_proceeds + self.intraday_credit_headroom + self.margin_headroom),
            )
        else:
            object.__setattr__(self, "buying_power", float(self.buying_power))
        maintenance_requirement = float(self.maintenance_margin_requirement)
        if maintenance_requirement < 0:
            raise ValueError("DailyLedgerSnapshot.maintenance_margin_requirement must be non-negative.")
        object.__setattr__(self, "maintenance_margin_requirement", maintenance_requirement)
        if self.maintenance_margin_excess is None:
            object.__setattr__(self, "maintenance_margin_excess", float(self.equity - maintenance_requirement))
        else:
            object.__setattr__(self, "maintenance_margin_excess", float(self.maintenance_margin_excess))
