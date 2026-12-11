"""Fill and event records for risk shadow ledgers."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from backtest.costs import calculate_execution_cost, cash_can_settle
from backtest.ledger_contracts import RiskEvent, RiskEventType, Side


def new_risk_row(
    ledger: Any, day: Any, *, code: str, side: Side, qty: int, price: float, cost_cfg: Any
) -> dict[str, Any] | None:
    execution = calculate_execution_cost(price, side=side, qty=qty, cfg=cost_cfg)
    if execution is None or not cash_can_settle(ledger.cash, execution.cash_delta):
        return None
    row = {
        "order_id": f"risk_{ledger.next_order_idx}",
        "trade_date": day.trade_date_text,
        "stock_code": code,
        "side": side,
        "qty": int(qty),
        "price": float(execution.execution_price),
        "commission": float(execution.commission),
        "stamp_tax": float(execution.stamp_tax),
        "slippage_cost": float(execution.slippage_cost),
        "total_cost": float(execution.total_cost),
        "cash_delta": float(execution.cash_delta),
        "note": day.note,
        "source": "risk",
        "before_ratio": float(day.raw_ratio),
        "after_ratio": float(day.effective_ratio),
        "risk_reason": str(day.risk_reason or ""),
        "risk_state": str(day.risk_state or ""),
        "dd_state": str(day.dd_state or ""),
    }
    if side == "buy" and any(
        str(previous.get("stock_code", "")).strip() == code and str(previous.get("side", "")).strip().lower() == "sell"
        for previous in ledger.rows
    ):
        _, separator, suffix = str(row.get("note", "") or "").partition("；")
        row["risk_reason"] = "风控恢复"
        row["note"] = f"风控恢复{separator}{suffix}" if separator else "风控恢复"
    shares_before = int(ledger.qty.get(code, 0) or 0)
    row.update(
        {
            "cash_before": float(ledger.cash),
            "cash_after": float(ledger.cash + float(row["cash_delta"])),
            "shares_before": shares_before,
            "shares_after": shares_before + qty if side == "buy" else max(shares_before - qty, 0),
        }
    )
    return row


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


def append_strategy_rejection_events(
    events: list[dict[str, Any]], day: Any, rejected_fills: Iterable[Mapping[str, Any]], *, event_prefix: str = ""
) -> None:
    for fill in rejected_fills:
        append_risk_event(
            events,
            day,
            event_type="reject",
            event_prefix=event_prefix,
            stock_code=str(fill.get("stock_code") or ""),
            order_id=str(fill.get("order_id") or ""),
            requested_qty=int(fill.get("requested_qty", fill.get("qty", 0)) or 0),
            reason=str(fill.get("reason") or "risk_rejected"),
            note="strategy order rejected by risk overlay",
        )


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


def risk_day_labels(
    *, raw_ratio: float, effective_ratio: float, risk_state: str, dd_state: str, position_label: str
) -> tuple[str, str]:
    reason = resolve_risk_reason(
        before_ratio=raw_ratio, after_ratio=effective_ratio, risk_state=risk_state, dd_state=dd_state
    )
    ratio_note = (
        f"风控调仓 {position_label} {raw_ratio:.4f} -> {effective_ratio:.4f}"
        if raw_ratio > 1e-12 or effective_ratio > 1e-12
        else "风控调仓"
    )
    state_notes = [
        note
        for note in (f"净值风控 {risk_state}" if risk_state else "", f"回撤风控 {dd_state}" if dd_state else "")
        if note
    ]
    return reason, "；".join([reason, ratio_note, *state_notes])


__all__ = [
    "append_risk_event",
    "append_strategy_rejection_events",
    "new_risk_row",
    "resolve_risk_reason",
    "risk_day_labels",
]
