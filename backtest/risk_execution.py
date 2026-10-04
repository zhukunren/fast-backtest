"""Cost and balance projection shared by portfolio and slot risk ledgers."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from trading.lot_rules import normalize_buy_qty

from .costs import calculate_execution_cost, is_cost_enabled, max_affordable_execution


def build_risk_fill_row(
    *, ledger: Any, day: Any, code: str, side: str, qty: int, price: float, cost_cfg: Any
) -> dict[str, Any] | None:
    if qty <= 0 or not math.isfinite(price) or price <= 0:
        return None
    execution = calculate_execution_cost(
        price, side=side, qty=qty, cfg=cost_cfg, cost_enabled=is_cost_enabled(cost_cfg)
    )
    if execution is None:
        return None
    return {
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


def new_risk_row(
    ledger: Any, day: Any, *, code: str, side: str, qty: int, price: float, cost_cfg: Any
) -> dict[str, Any] | None:
    row = build_risk_fill_row(ledger=ledger, day=day, code=code, side=side, qty=qty, price=price, cost_cfg=cost_cfg)
    if row is None:
        return None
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


def affordable_risk_quantity(
    *,
    cash: float,
    code: str,
    qty: int,
    price: float,
    lot_size: int,
    allow_partial_fill: bool,
    cost_cfg: Any,
    accepts_quantity: Callable[[int], bool],
) -> int:
    if not math.isfinite(price) or price <= 0:
        return 0
    normalized_qty = normalize_buy_qty(code, qty, lot_size=lot_size)
    if normalized_qty <= 0 or (not allow_partial_fill and normalized_qty != qty):
        return 0
    qty = normalized_qty
    if allow_partial_fill:
        probe = calculate_execution_cost(price, side="buy", qty=1, cfg=cost_cfg, cost_enabled=is_cost_enabled(cost_cfg))
        if probe is None:
            return 0
        execution = max_affordable_execution(
            cash=cash,
            qty_limit=qty,
            lot_size=lot_size,
            raw_price=probe.execution_price,
            execution_price=probe.execution_price,
            cfg=cost_cfg,
            stock_code=code,
            cost_enabled=is_cost_enabled(cost_cfg),
        )
        qty = int(execution.qty) if execution is not None else 0
        while qty > 0:
            if accepts_quantity(qty):
                return qty
            qty = normalize_buy_qty(code, qty - 1, lot_size=lot_size)
        return 0
    return qty if accepts_quantity(qty) else 0
