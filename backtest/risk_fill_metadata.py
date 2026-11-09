"""Shared labels and event records for synthetic risk-ledger fills."""

from __future__ import annotations

from typing import Any

from .ledger_contracts import RiskEvent, RiskEventType


def append_risk_event(
    events: list[dict[str, Any]],
    day: Any,
    *,
    event_type: RiskEventType,
    event_prefix: str = "",
    before_ratio: float | None = None,
    after_ratio: float | None = None,
    stock_code: str = "",
    order_id: str = "",
    requested_qty: int = 0,
    filled_qty: int = 0,
    reason: str = "",
    note: str = "",
) -> None:
    event = RiskEvent(
        event_id=f"risk_event_{event_prefix}_{len(events) + 1}" if event_prefix else f"risk_event_{len(events) + 1}",
        trade_date=day.trade_date,
        event_type=event_type,
        risk_state=day.risk_state,
        dd_state=day.dd_state,
        before_ratio=day.raw_ratio if before_ratio is None else before_ratio,
        after_ratio=day.effective_ratio if after_ratio is None else after_ratio,
        stock_code=stock_code,
        order_id=order_id,
        requested_qty=max(int(requested_qty), 0),
        filled_qty=max(int(filled_qty), 0),
        reason=reason,
        note=note,
    )
    events.append(event.to_record())


def resolve_risk_reason(*, before_ratio: float, after_ratio: float, risk_state: str, dd_state: str) -> str:
    normalized_risk_state = str(risk_state or "").strip().upper()
    normalized_dd_state = str(dd_state or "").strip().upper()
    if after_ratio > before_ratio + 1e-12:
        return "风控恢复"
    if (
        normalized_risk_state
        and normalized_risk_state != "NORMAL"
        and normalized_dd_state
        and normalized_dd_state != "NORMAL"
    ):
        return "净值/回撤风控触发"
    if normalized_dd_state and normalized_dd_state != "NORMAL":
        return "回撤风控触发"
    if normalized_risk_state and normalized_risk_state != "NORMAL":
        return "净值风控触发"
    return "风控调仓"


__all__ = ["append_risk_event", "resolve_risk_reason"]
