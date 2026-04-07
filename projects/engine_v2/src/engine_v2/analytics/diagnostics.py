"""Diagnostics builders for the minimal V2 analytics layer."""
from __future__ import annotations

from typing import TYPE_CHECKING

from .assess import build_assess_summary
from .curve import build_curve_view
from .trade_log import build_trade_log

if TYPE_CHECKING:
    from engine_v2.api.models import RunResult


def build_diagnostics_payload(*, result: RunResult) -> dict[str, object]:
    curve = build_curve_view(result.ledger)
    assess = build_assess_summary(
        result.ledger,
        fill_count=len(result.fills),
        order_count=len(result.orders),
        rejection_count=len(result.rejections),
    )
    trade_log = build_trade_log(result.fills)
    rejections = tuple(
        {
            "rejection_id": rejection.rejection_id,
            "order_id": rejection.order_id,
            "stage": rejection.stage,
            "trade_date": rejection.trade_date,
            "symbol": rejection.symbol,
            "side": rejection.side.value,
            "requested_quantity": float(rejection.requested_quantity),
            "reason_code": rejection.reason_code,
            "message": rejection.message,
            "metadata": dict(rejection.metadata),
        }
        for rejection in result.rejections
    )
    return {
        "status": "ok",
        "run_id": result.run_id,
        "has_activity": result.has_activity(),
        "curve": curve,
        "assess": assess,
        "trade_log": trade_log,
        "rejections": rejections,
    }


__all__ = ["build_diagnostics_payload"]
