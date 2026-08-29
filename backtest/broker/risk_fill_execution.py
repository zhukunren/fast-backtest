"""Pricing and affordability helpers for broker risk fills."""
from __future__ import annotations

import math
from typing import Any

from trading.lot_rules import buy_qty_step, normalize_buy_qty
from ..costs import apply_slippage, cost_from_config, get_tc, is_cost_enabled
from .buy_execution import max_affordable_buy_qty
from .risk_fill_primitives import RiskDay, RiskLedger, valuation_price


def build_risk_fill_row(*, ledger: RiskLedger, day: RiskDay, code: str, side: str, qty: int, price: float, cost_cfg: Any) -> dict[str, Any] | None:
    if qty <= 0 or not math.isfinite(price) or price <= 0:
        return None
    cost_enabled = is_cost_enabled(cost_cfg)
    slippage_bps = float(getattr(get_tc(cost_cfg), "slippage_bps", 0.0) or 0.0) if cost_enabled else 0.0
    exec_price = float(apply_slippage(price, side, slippage_bps))
    notional = float(qty) * exec_price
    slippage_cost = max(exec_price - float(price), 0.0) * qty if side == "buy" else max(float(price) - exec_price, 0.0) * qty
    breakdown = cost_from_config(cost_cfg if cost_enabled else None, side=side, notional=notional, slippage_cost=0.0)
    total_cost = float(breakdown.total)
    cash_delta = -(notional + total_cost) if side == "buy" else notional - total_cost
    return {
        "order_id": f"risk_{ledger.next_order_idx}",
        "trade_date": day.trade_date_text,
        "stock_code": code,
        "side": side,
        "qty": int(qty),
        "price": exec_price,
        "commission": float(breakdown.commission),
        "stamp_tax": float(breakdown.stamp_tax),
        "slippage_cost": float(slippage_cost),
        "total_cost": total_cost,
        "cash_delta": float(cash_delta),
        "note": day.note,
        "source": "risk",
        "before_ratio": float(day.raw_ratio),
        "after_ratio": float(day.effective_ratio),
        "risk_reason": str(day.risk_reason or ""),
        "risk_state": str(day.risk_state or ""),
        "dd_state": str(day.dd_state or ""),
    }


def new_risk_row(ledger: RiskLedger, day: RiskDay, *, code: str, side: str, qty: int, price: float, cost_cfg: Any) -> dict[str, Any] | None:
    row = build_risk_fill_row(ledger=ledger, day=day, code=code, side=side, qty=qty, price=price, cost_cfg=cost_cfg)
    if row is None:
        return None
    if side == "buy" and any(str(previous.get("stock_code", "")).strip() == code and str(previous.get("side", "")).strip().lower() == "sell" for previous in ledger.rows):
        _, separator, suffix = str(row.get("note", "") or "").partition("；")
        row["risk_reason"] = "风控恢复"
        row["note"] = f"风控恢复{separator}{suffix}" if separator else "风控恢复"
    shares_before = int(ledger.qty.get(code, 0) or 0)
    row.update({"cash_before": float(ledger.cash), "cash_after": float(ledger.cash + float(row["cash_delta"])), "shares_before": shares_before, "shares_after": shares_before + qty if side == "buy" else max(shares_before - qty, 0)})
    return row


def buy_preserves_account_constraints(ledger: RiskLedger, day: RiskDay, *, code: str, qty: int, price: float, lot_size: int, cost_cfg: Any) -> bool:
    row = new_risk_row(ledger, day, code=code, side="buy", qty=qty, price=price, cost_cfg=cost_cfg)
    if row is None:
        return False
    cash = float(ledger.cash + float(row["cash_delta"]))
    position_value = sum(int(current_qty) * valuation_price(ledger, day, current_code) for current_code, current_qty in ledger.qty.items()) + qty * valuation_price(ledger, day, code)
    equity = cash + position_value
    if cash < -1e-9 or equity <= 0:
        return False
    tolerance = buy_qty_step(code, lot_size=lot_size) * valuation_price(ledger, day, code) / equity
    return position_value / equity <= max(float(day.effective_ratio), 0.0) + tolerance + 1e-12


def affordable_risk_buy_qty(ledger: RiskLedger, *, code: str, qty: int, price: float, lot_size: int, allow_partial_fill: bool, cost_cfg: Any, day: RiskDay) -> int:
    if not math.isfinite(price) or price <= 0:
        return 0
    normalized_qty = normalize_buy_qty(code, qty, lot_size=lot_size)
    if normalized_qty <= 0 or (not allow_partial_fill and normalized_qty != qty):
        return 0
    qty = normalized_qty
    if allow_partial_fill:
        slippage_bps = float(getattr(get_tc(cost_cfg), "slippage_bps", 0.0) or 0.0) if is_cost_enabled(cost_cfg) else 0.0
        exec_price = float(apply_slippage(price, "buy", slippage_bps))
        affordable_qty, *_ = max_affordable_buy_qty(cash=ledger.cash, qty_limit=qty, lot_size=lot_size, exec_price=exec_price, cost_cfg=cost_cfg, stock_code=code)
        while affordable_qty > 0:
            if buy_preserves_account_constraints(ledger, day, code=code, qty=affordable_qty, price=price, lot_size=lot_size, cost_cfg=cost_cfg):
                return affordable_qty
            affordable_qty = normalize_buy_qty(code, affordable_qty - 1, lot_size=lot_size)
        return 0
    return qty if buy_preserves_account_constraints(ledger, day, code=code, qty=qty, price=price, lot_size=lot_size, cost_cfg=cost_cfg) else 0


__all__ = ["affordable_risk_buy_qty", "build_risk_fill_row", "buy_preserves_account_constraints", "new_risk_row"]
