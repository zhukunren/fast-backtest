"""Preparation state for broker buy requests."""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from trading.lot_rules import buy_qty_step, normalize_buy_qty

from ..costs import cost_from_config, get_tc, is_cost_enabled
from .engine_primitives import execution_price, finite_positive_price


@dataclass(frozen=True, slots=True)
class BuyRequest:
    raw_price: float
    qty: int
    lot_size: int


@dataclass(frozen=True, slots=True)
class BuyOrderDecision:
    qty: int
    price: float
    status: Literal["rejected", "skipped"]
    reason: str


@dataclass(frozen=True, slots=True)
class PreparedBuy:
    raw_price: float
    exec_price: float
    qty: int
    notional: float
    commission: float
    stamp_tax: float
    total_cost: float
    slippage_cost: float
    cash_required: float


def buy_cost_breakdown(
    cost_cfg: object,
    *,
    qty: int,
    exec_price: float,
) -> tuple[float, float, float, float]:
    notional = float(qty) * float(exec_price)
    if notional <= 0:
        return 0.0, 0.0, 0.0, 0.0
    if not is_cost_enabled(cost_cfg):
        return notional, 0.0, 0.0, 0.0
    breakdown = cost_from_config(
        cost_cfg,
        side="buy",
        notional=notional,
        slippage_cost=0.0,
    )
    return (
        notional,
        float(breakdown.commission),
        float(breakdown.stamp_tax),
        float(breakdown.total),
    )


def max_affordable_buy_qty(
    *,
    cash: float,
    qty_limit: int,
    lot_size: int,
    exec_price: float,
    cost_cfg: object,
    stock_code: str | None = None,
) -> tuple[int, float, float, float, float]:
    qty_limit = normalize_buy_qty(stock_code, qty_limit, lot_size=lot_size)
    if cash <= 0 or qty_limit <= 0 or exec_price <= 0:
        return 0, 0.0, 0.0, 0.0, 0.0

    best_qty = 0
    best_tuple = (0.0, 0.0, 0.0, 0.0)
    left = 1
    step = buy_qty_step(stock_code, lot_size=lot_size)
    right = qty_limit // step
    while left <= right:
        mid = (left + right) // 2
        qty = normalize_buy_qty(stock_code, mid * step, lot_size=lot_size)
        notional, commission, stamp_tax, total_cost = buy_cost_breakdown(
            cost_cfg,
            qty=qty,
            exec_price=exec_price,
        )
        needed = float(math.fsum([notional, total_cost]))
        if needed <= cash:
            best_qty = qty
            best_tuple = (notional, commission, stamp_tax, total_cost)
            left = mid + 1
        else:
            right = mid - 1
    return (best_qty, *best_tuple)


def normalize_buy_request(
    *,
    cfg: object,
    stock_code: str,
    price: float,
    qty: int,
    has_position: bool,
    position_count: int,
) -> BuyRequest | BuyOrderDecision | None:
    raw_price = finite_positive_price(price)
    if raw_price is None:
        return None
    if qty <= 0:
        return BuyOrderDecision(0, raw_price, "skipped", "qty<=0")

    lot_size = max(int(getattr(cfg, "lot_size", 1) or 1), 1)
    normalized_qty = normalize_buy_qty(stock_code, qty, lot_size=lot_size)
    if normalized_qty <= 0:
        return BuyOrderDecision(0, raw_price, "skipped", "below_lot_size")
    max_positions = int(getattr(cfg, "max_positions", 0) or 0)
    if max_positions > 0 and not has_position and position_count >= max_positions:
        return BuyOrderDecision(normalized_qty, raw_price, "rejected", "max_positions")
    return BuyRequest(raw_price, normalized_qty, lot_size)


def _prepared_buy(
    request: BuyRequest,
    *,
    exec_price: float,
    costs: tuple[float, float, float, float],
) -> PreparedBuy:
    notional, commission, stamp_tax, total_cost = costs
    return PreparedBuy(
        raw_price=request.raw_price,
        exec_price=float(exec_price),
        qty=request.qty,
        notional=float(notional),
        commission=float(commission),
        stamp_tax=float(stamp_tax),
        total_cost=float(total_cost),
        slippage_cost=max(float(exec_price) - request.raw_price, 0.0) * request.qty,
        cash_required=float(math.fsum([notional, total_cost])),
    )


def prepare_buy_execution(
    request: BuyRequest,
    *,
    cash: float,
    cost_cfg: object,
    allow_partial_fill: bool,
    stock_code: str,
) -> PreparedBuy | BuyOrderDecision:
    tc = get_tc(cost_cfg)
    slippage_bps = getattr(tc, "slippage_bps", None) if is_cost_enabled(cost_cfg) else 0.0
    exec_price = execution_price(request.raw_price, side="buy", slippage_bps=slippage_bps)
    notional = float(request.qty) * float(exec_price)
    if not math.isfinite(notional) or notional <= 0:
        return BuyOrderDecision(0, float(exec_price), "rejected", "notional<=0")

    costs = buy_cost_breakdown(cost_cfg, qty=request.qty, exec_price=exec_price)
    prepared = _prepared_buy(request, exec_price=exec_price, costs=costs)
    if prepared.cash_required <= cash:
        return prepared
    if not allow_partial_fill:
        return BuyOrderDecision(request.qty, float(exec_price), "rejected", "insufficient_cash")

    affordable = max_affordable_buy_qty(
        cash=float(cash),
        qty_limit=request.qty,
        lot_size=request.lot_size,
        exec_price=float(exec_price),
        cost_cfg=cost_cfg,
        stock_code=stock_code,
    )
    affordable_qty, *affordable_costs = affordable
    if affordable_qty <= 0:
        return BuyOrderDecision(0, float(exec_price), "rejected", "insufficient_cash")
    partial_request = BuyRequest(request.raw_price, affordable_qty, request.lot_size)
    return _prepared_buy(
        partial_request,
        exec_price=exec_price,
        costs=tuple(affordable_costs),
    )


__all__ = [
    "BuyOrderDecision",
    "BuyRequest",
    "PreparedBuy",
    "buy_cost_breakdown",
    "max_affordable_buy_qty",
    "normalize_buy_request",
    "prepare_buy_execution",
]
