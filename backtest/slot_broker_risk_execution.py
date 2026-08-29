"""Risk fill pricing and account-affordability calculations."""
from __future__ import annotations

import math
from typing import Any, cast

from trading.lot_rules import buy_qty_step, normalize_buy_qty
from .broker.buy_execution import max_affordable_buy_qty
from .costs import apply_slippage, cost_from_config, get_tc, is_cost_enabled
from .slot_broker_risk_primitives import (
    RiskDayContext,
    SlotShadowState,
    trade_price,
    valuation_price,
)


def build_risk_fill_row(
    day: RiskDayContext,
    state: SlotShadowState,
    *,
    stock_code: str,
    side: str,
    qty: int,
    raw_price: float,
    cost_cfg: Any,
) -> dict[str, object] | None:
    if qty <= 0 or not math.isfinite(raw_price) or raw_price <= 0:
        return None
    cost_enabled = is_cost_enabled(cost_cfg)
    slippage_bps = float(getattr(get_tc(cost_cfg), "slippage_bps", 0.0) or 0.0) if cost_enabled else 0.0
    exec_price = float(apply_slippage(raw_price, side, slippage_bps))
    notional = float(qty) * exec_price
    slippage_cost = (
        max(exec_price - float(raw_price), 0.0) * qty
        if side == "buy"
        else max(float(raw_price) - exec_price, 0.0) * qty
    )
    breakdown = cost_from_config(
        cost_cfg if cost_enabled else None,
        side=side,
        notional=notional,
        slippage_cost=0.0,
    )
    total_cost = float(breakdown.total)
    cash_delta = -(notional + total_cost) if side == "buy" else notional - total_cost
    shares_before = int(state.quantities.get(stock_code, 0) or 0)
    shares_after = shares_before + qty if side == "buy" else max(shares_before - qty, 0)
    is_recovery_buy = side == "buy" and any(
        str(previous.get("stock_code", "")).strip() == stock_code
        and str(previous.get("side", "")).strip().lower() == "sell"
        for previous in state.rows
    )
    fill_reason = "风控恢复" if is_recovery_buy else str(day.risk_reason or "")
    fill_note = str(day.note or "")
    if fill_reason != str(day.risk_reason or ""):
        _, separator, suffix = fill_note.partition("；")
        fill_note = f"{fill_reason}{separator}{suffix}" if separator else fill_reason
    return {
        "order_id": f"risk_{state.next_order_idx}",
        "slot_id": day.slot_id,
        "trade_date": day.trade_date_text,
        "stock_code": stock_code,
        "stock_name": "",
        "side": side,
        "qty": int(qty),
        "price": exec_price,
        "commission": float(breakdown.commission),
        "stamp_tax": float(breakdown.stamp_tax),
        "slippage_cost": float(slippage_cost),
        "total_cost": total_cost,
        "cash_delta": float(cash_delta),
        "cash_before": float(state.cash),
        "cash_after": float(state.cash + cash_delta),
        "shares_before": shares_before,
        "shares_after": shares_after,
        "exec_price_type": "close",
        "source": "risk",
        "note": fill_note,
        "before_ratio": float(day.raw_ratio),
        "after_ratio": float(day.effective_ratio),
        "risk_reason": fill_reason,
        "risk_state": str(day.risk_state or ""),
        "dd_state": str(day.dd_state or ""),
    }


def buy_preserves_account_constraints(
    day: RiskDayContext,
    state: SlotShadowState,
    *,
    stock_code: str,
    qty: int,
    lot_size: int,
    cost_cfg: Any,
) -> bool:
    projected = build_risk_fill_row(
        day,
        state,
        stock_code=stock_code,
        side="buy",
        qty=qty,
        raw_price=trade_price(day, stock_code),
        cost_cfg=cost_cfg,
    )
    if projected is None:
        return False
    cash = float(state.cash + float(cast(Any, projected["cash_delta"])))
    position_value = sum(
        int(current_qty) * valuation_price(state, day, current_code)
        for current_code, current_qty in state.quantities.items()
    ) + qty * valuation_price(state, day, stock_code)
    equity = cash + position_value
    if cash < -1e-9 or equity <= 0:
        return False
    tolerance = buy_qty_step(stock_code, lot_size=lot_size) * valuation_price(state, day, stock_code) / equity
    return position_value / equity <= max(float(day.effective_ratio), 0.0) + tolerance + 1e-12


def affordable_risk_buy_qty(
    day: RiskDayContext,
    state: SlotShadowState,
    *,
    stock_code: str,
    qty: int,
    price: float,
    lot_size: int,
    allow_partial_fill: bool,
    cost_cfg: Any,
) -> int:
    if not math.isfinite(price) or price <= 0:
        return 0
    normalized_qty = normalize_buy_qty(stock_code, qty, lot_size=lot_size)
    if normalized_qty <= 0 or (not allow_partial_fill and normalized_qty != qty):
        return 0
    qty = normalized_qty
    if allow_partial_fill:
        slippage_bps = float(getattr(get_tc(cost_cfg), "slippage_bps", 0.0) or 0.0) if is_cost_enabled(cost_cfg) else 0.0
        exec_price = float(apply_slippage(price, "buy", slippage_bps))
        affordable_qty, *_ = max_affordable_buy_qty(
            cash=float(state.cash),
            qty_limit=qty,
            lot_size=lot_size,
            exec_price=exec_price,
            cost_cfg=cost_cfg,
            stock_code=stock_code,
        )
        while affordable_qty > 0:
            if buy_preserves_account_constraints(
                day,
                state,
                stock_code=stock_code,
                qty=affordable_qty,
                lot_size=lot_size,
                cost_cfg=cost_cfg,
            ):
                return affordable_qty
            affordable_qty = normalize_buy_qty(stock_code, affordable_qty - 1, lot_size=lot_size)
        return 0
    return (
        qty
        if buy_preserves_account_constraints(
            day,
            state,
            stock_code=stock_code,
            qty=qty,
            lot_size=lot_size,
            cost_cfg=cost_cfg,
        )
        else 0
    )


__all__ = ["affordable_risk_buy_qty", "build_risk_fill_row", "buy_preserves_account_constraints"]
