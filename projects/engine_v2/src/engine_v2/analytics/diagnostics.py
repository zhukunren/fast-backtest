"""Diagnostics builders for the minimal V2 analytics layer."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .broker_report import build_broker_report
from .order_events import build_order_events
from .replay import build_execution_replay
from .assess import build_assess_summary
from .curve import build_curve_view
from .trade_log import build_trade_log

if TYPE_CHECKING:
    from engine_v2.api.models import RunResult


def build_diagnostics_payload(*, result: RunResult) -> dict[str, object]:
    curve = build_curve_view(result.ledger)
    intent_head = _build_intent_head(result.intents)
    intent_side_counts = _count_intent_sides(result.intents)
    assess = build_assess_summary(
        result.ledger,
        fill_count=len(result.fills),
        order_count=len(result.orders),
        rejection_count=len(result.rejections),
    )
    trade_log = build_trade_log(result.fills)
    order_events = build_order_events(result.events)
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
    execution_replay = build_execution_replay(
        fills=result.fills,
        events=result.events,
        rejections=result.rejections,
    )
    broker_report = build_broker_report(
        fills=result.fills,
        events=result.events,
        rejections=result.rejections,
    )
    return {
        "status": "ok",
        "run_id": result.run_id,
        "has_activity": result.has_activity(),
        "intent_count": len(result.intents),
        "intent_head": intent_head,
        "intent_side_counts": intent_side_counts,
        "curve": curve,
        "assess": assess,
        "trade_log": trade_log,
        "order_events": order_events,
        "rejections": rejections,
        "execution_replay": execution_replay,
        "broker_report": broker_report,
    }


def _build_intent_head(intents: tuple[Any, ...], *, limit: int = 20) -> tuple[dict[str, object], ...]:
    rows: list[dict[str, object]] = []
    for intent in intents[: max(0, int(limit))]:
        side = getattr(intent, "side", None)
        rows.append(
            {
                "trade_date": str(getattr(intent, "trade_date", "")),
                "symbol": str(getattr(intent, "symbol", "")),
                "side": str(getattr(side, "value", side) or ""),
                "score": _optional_float(getattr(intent, "score", None)),
                "strength": _optional_float(getattr(intent, "strength", None)),
                "target_weight": _optional_float(getattr(intent, "target_weight", None)),
            }
        )
    return tuple(rows)


def _optional_float(value: object) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except Exception:
        return None


def _count_intent_sides(intents: tuple[Any, ...]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for intent in intents:
        side = getattr(intent, "side", None)
        key = str(getattr(side, "value", side) or "unknown")
        counts[key] = counts.get(key, 0) + 1
    return dict(sorted(counts.items(), key=lambda item: item[0].casefold()))


__all__ = ["build_diagnostics_payload"]
