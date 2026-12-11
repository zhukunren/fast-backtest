"""Preparation state for broker buy requests."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from trading.lot_rules import normalize_buy_qty

from ..costs import ExecutionCost, calculate_execution_cost, fit_buy_execution_to_cash
from .engine_primitives import finite_positive_price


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
    execution: ExecutionCost
    requested_qty: int


def normalize_buy_request(
    *, cfg: object, stock_code: str, price: float, qty: int, has_position: bool, position_count: int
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


def prepare_buy_execution(
    request: BuyRequest, *, cash: float, cost_cfg: object, allow_partial_fill: bool, stock_code: str
) -> PreparedBuy | BuyOrderDecision:
    execution = calculate_execution_cost(request.raw_price, side="buy", qty=request.qty, cfg=cost_cfg)
    if execution is None:
        return BuyOrderDecision(0, float(request.raw_price), "rejected", "notional<=0")
    affordable_execution = fit_buy_execution_to_cash(
        execution,
        cash=cash,
        lot_size=request.lot_size,
        allow_partial_fill=allow_partial_fill,
        cfg=cost_cfg,
        stock_code=stock_code,
    )
    if affordable_execution is None:
        rejected_qty = 0 if allow_partial_fill else request.qty
        return BuyOrderDecision(rejected_qty, execution.execution_price, "rejected", "insufficient_cash")
    return PreparedBuy(affordable_execution, request.qty)


__all__ = ["BuyOrderDecision", "BuyRequest", "PreparedBuy", "normalize_buy_request", "prepare_buy_execution"]
