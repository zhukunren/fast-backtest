"""Assess-style summary helpers for the minimal V2 analytics layer."""
from __future__ import annotations

from collections.abc import Sequence

from engine_v2.domain.snapshots import DailyLedgerSnapshot


def build_assess_summary(
    ledger: Sequence[DailyLedgerSnapshot],
    *,
    fill_count: int,
    order_count: int,
    rejection_count: int,
) -> dict[str, float | int]:
    if not ledger:
        return {
            "start_equity": 0.0,
            "end_equity": 0.0,
            "total_return": 0.0,
            "max_drawdown": 0.0,
            "fill_count": fill_count,
            "order_count": order_count,
            "rejection_count": rejection_count,
        }

    start_equity = float(ledger[0].equity)
    end_equity = float(ledger[-1].equity)
    total_return = float(end_equity / start_equity - 1.0) if start_equity else 0.0

    peak = float("-inf")
    max_drawdown = 0.0
    for snapshot in ledger:
        peak = max(peak, float(snapshot.equity))
        if peak > 0:
            drawdown = float(snapshot.equity / peak - 1.0)
            max_drawdown = min(max_drawdown, drawdown)

    return {
        "start_equity": start_equity,
        "end_equity": end_equity,
        "total_return": total_return,
        "max_drawdown": float(max_drawdown),
        "fill_count": int(fill_count),
        "order_count": int(order_count),
        "rejection_count": int(rejection_count),
    }


__all__ = ["build_assess_summary"]
