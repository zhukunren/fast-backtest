"""Snapshot builders for the minimal V2 accounting engine."""
from __future__ import annotations

from engine_v2.domain.snapshots import DailyLedgerSnapshot
from engine_v2.execution.margin import maintenance_margin_excess, maintenance_margin_requirement


def build_daily_snapshot(
    *,
    trade_date: str,
    cash: float,
    market_value_long: float,
    realized_pnl: float,
    unrealized_pnl: float,
    market_value_short: float = 0.0,
    blocked_cash: float = 0.0,
    pending_proceeds: float = 0.0,
    intraday_credit_used: float = 0.0,
    intraday_credit_limit: float = 0.0,
    margin_loan: float = 0.0,
    max_margin_loan: float = 0.0,
    long_maintenance_margin_ratio: float = 0.0,
    short_maintenance_margin_ratio: float = 0.0,
) -> DailyLedgerSnapshot:
    gross_exposure = float(market_value_long + market_value_short)
    net_exposure = float(market_value_long - market_value_short)
    available_cash = float(cash - blocked_cash)
    intraday_credit_headroom = float(max(0.0, intraday_credit_limit - intraday_credit_used))
    margin_headroom = float(max(0.0, max_margin_loan - margin_loan))
    buying_power = float(available_cash + pending_proceeds + intraday_credit_headroom + margin_headroom)
    equity = float(cash + pending_proceeds + market_value_long - market_value_short - margin_loan)
    maintenance_requirement = maintenance_margin_requirement(
        market_value_long=market_value_long,
        market_value_short=market_value_short,
        long_maintenance_margin_ratio=long_maintenance_margin_ratio,
        short_maintenance_margin_ratio=short_maintenance_margin_ratio,
    )
    maintenance_excess = maintenance_margin_excess(
        equity=equity,
        maintenance_requirement=maintenance_requirement,
    )
    return DailyLedgerSnapshot(
        trade_date=trade_date,
        cash=float(cash),
        market_value_long=float(market_value_long),
        market_value_short=float(market_value_short),
        gross_exposure=gross_exposure,
        net_exposure=net_exposure,
        realized_pnl=float(realized_pnl),
        unrealized_pnl=float(unrealized_pnl),
        equity=equity,
        blocked_cash=float(blocked_cash),
        available_cash=available_cash,
        pending_proceeds=float(pending_proceeds),
        intraday_credit_used=float(intraday_credit_used),
        intraday_credit_headroom=intraday_credit_headroom,
        margin_loan=float(margin_loan),
        margin_headroom=margin_headroom,
        buying_power=buying_power,
        maintenance_margin_requirement=maintenance_requirement,
        maintenance_margin_excess=maintenance_excess,
    )


__all__ = ["build_daily_snapshot"]
