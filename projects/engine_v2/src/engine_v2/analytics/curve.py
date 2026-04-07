"""Equity-curve helpers for the minimal V2 analytics layer."""
from __future__ import annotations

from collections.abc import Sequence

from engine_v2.domain.snapshots import DailyLedgerSnapshot


def build_curve_view(ledger: Sequence[DailyLedgerSnapshot]) -> tuple[dict[str, float | str | None], ...]:
    rows: list[dict[str, float | str | None]] = []
    prev_equity: float | None = None
    for snapshot in ledger:
        daily_return = None
        if prev_equity not in (None, 0):
            daily_return = float(snapshot.equity / prev_equity - 1.0)
        rows.append(
            {
                "trade_date": snapshot.trade_date,
                "equity": float(snapshot.equity),
                "cash": float(snapshot.cash),
                "blocked_cash": float(snapshot.blocked_cash),
                "available_cash": float(snapshot.available_cash),
                "pending_proceeds": float(snapshot.pending_proceeds),
                "intraday_credit_used": float(snapshot.intraday_credit_used),
                "intraday_credit_headroom": float(snapshot.intraday_credit_headroom),
                "margin_loan": float(snapshot.margin_loan),
                "margin_headroom": float(snapshot.margin_headroom),
                "buying_power": float(snapshot.buying_power),
                "maintenance_margin_requirement": float(snapshot.maintenance_margin_requirement),
                "maintenance_margin_excess": float(snapshot.maintenance_margin_excess),
                "market_value_long": float(snapshot.market_value_long),
                "market_value_short": float(snapshot.market_value_short),
                "gross_exposure": float(snapshot.gross_exposure),
                "net_exposure": float(snapshot.net_exposure),
                "daily_return": daily_return,
            }
        )
        prev_equity = float(snapshot.equity)
    return tuple(rows)


__all__ = ["build_curve_view"]
