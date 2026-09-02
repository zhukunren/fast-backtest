"""Context and order-rejection primitives for cash execution."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from core.constants import FLOAT_TOLERANCE
from trading.lot_rules import normalize_buy_qty
from ..constraints import is_limit_locked, is_no_trade_day
from ..costs import apply_slippage
from ..ledger_contracts import FillEvent, OrderIntent
from .quote_utils import build_last_valid_mark_prices, is_valid_quote_price


def last_valid_mark_price(open_arr: np.ndarray, close_arr: np.ndarray) -> float | None:
    marks = build_last_valid_mark_prices(open_arr, close_arr)
    if len(marks) == 0:
        return None
    price = marks[-1]
    return float(price) if is_valid_quote_price(price) else None


def execution_price(raw_price: object, *, side: str, slippage_bps: object) -> float | None:
    if not is_valid_quote_price(raw_price):
        return None
    try:
        price = apply_slippage(float(raw_price), side, slippage_bps)
    except (ArithmeticError, TypeError, ValueError, OverflowError):
        return None
    return float(price) if is_valid_quote_price(price) else None


def resolve_text(values: np.ndarray | None, idx: int) -> str:
    if values is None or idx < 0 or idx >= len(values):
        return ""
    value = values[idx]
    if value is None:
        return ""
    text = str(value).strip()
    return "" if not text or text.lower() == "nan" else text


@dataclass(slots=True)
class CashExecutionContext:
    open_arr: np.ndarray
    high_arr: np.ndarray
    low_arr: np.ndarray
    close_arr: np.ndarray
    vol_arr: np.ndarray | None
    prev_close_arr: np.ndarray
    trade_date_arr: np.ndarray | None
    stock_code_arr: np.ndarray | None
    stock_name_arr: np.ndarray | None
    buy_price: np.ndarray | None
    sell_price: np.ndarray | None
    commission_arr: np.ndarray | None
    stamp_arr: np.ndarray | None
    slippage_arr: np.ndarray | None
    total_cost_arr: np.ndarray | None
    trade_return_arr: np.ndarray | None
    collect_arrays: bool
    buy_timing: str
    sell_timing: str
    lot_size: int
    cash_buffer_pct: float
    allow_partial_fill: bool
    max_gross_exposure: float
    single_position_cap_ratio: float | None
    cons: Any
    cfg: Any
    tc: Any
    cost_enabled: bool
    fill_events: list[dict[str, object]]
    order_events: list[dict[str, object]]
    fill_event_seq: int = 0
    order_event_seq: int = 0

    @property
    def default_sell_price_type(self) -> str:
        return "open" if self.sell_timing == "next_open" else "close"

    def append_fill_event(
        self,
        *,
        idx: int,
        side: str,
        qty: int,
        exec_price: float,
        commission: float,
        stamp_tax: float,
        slippage_cost: float,
        total_cost: float,
        cash_before: float,
        cash_after: float,
        shares_before: int,
        shares_after: int,
        exec_price_type: str,
        note: str = "",
    ) -> None:
        if not self.collect_arrays or qty <= 0:
            return
        self.fill_event_seq += 1
        event = FillEvent(
            order_id=f"slot_fill_{self.fill_event_seq}",
            trade_date=resolve_text(self.trade_date_arr, idx),
            stock_code=resolve_text(self.stock_code_arr, idx),
            side=side,
            qty=int(qty),
            price=float(exec_price),
            commission=float(commission),
            stamp_tax=float(stamp_tax),
            slippage_cost=float(slippage_cost),
            total_cost=float(total_cost),
            cash_delta=float(cash_after) - float(cash_before),
            cash_before=float(cash_before),
            cash_after=float(cash_after),
            source="strategy",
            exec_price_type=str(exec_price_type),
            note=str(note or ""),
        )
        record = event.to_record()
        record.update(
            {
                "_slot_event_seq": self.fill_event_seq,
                "stock_name": resolve_text(self.stock_name_arr, idx),
                "shares_before": int(shares_before),
                "shares_after": int(shares_after),
            }
        )
        self.fill_events.append(record)

    def append_order_event(
        self,
        *,
        idx: int,
        side: str,
        qty: int,
        filled_qty: int,
        price: float,
        status: str,
        reason: str,
        cash_before: float,
        cash_after: float,
        shares_before: int,
        shares_after: int,
        exec_price_type: str,
        note: str = "",
    ) -> None:
        if not self.collect_arrays:
            return
        self.order_event_seq += 1
        requested_qty = int(max(qty, 0))
        normalized_filled_qty = int(max(filled_qty, 0))
        event = OrderIntent(
            order_id=f"slot_order_{self.order_event_seq}",
            trade_date=resolve_text(self.trade_date_arr, idx),
            stock_code=resolve_text(self.stock_code_arr, idx),
            side=side,
            requested_qty=requested_qty,
            price=float(price),
            status=status,
            filled_qty=normalized_filled_qty,
            reason=str(reason or ""),
            source="strategy",
            exec_price_type=str(exec_price_type),
            note=str(note or ""),
        )
        record = event.to_record()
        record.update(
            {
                "_slot_event_seq": self.order_event_seq,
                "stock_name": resolve_text(self.stock_name_arr, idx),
                "cash_before": float(cash_before),
                "cash_after": float(cash_after),
                "shares_before": int(shares_before),
                "shares_after": int(shares_after),
            }
        )
        self.order_events.append(record)


def previous_close(ctx: CashExecutionContext, idx: int) -> float | None:
    try:
        value = float(ctx.prev_close_arr[idx])
    except (IndexError, TypeError, ValueError):
        return None
    return value if np.isfinite(value) and value > FLOAT_TOLERANCE else None


def buy_budget(ctx: CashExecutionContext, *, cash: float, shares: int, close_price: float) -> float:
    if not np.isfinite(cash) or cash <= 0:
        return 0.0
    if shares > 0 and not is_valid_quote_price(close_price):
        return 0.0
    close_price = close_price if shares > 0 else 0.0
    equity = cash + shares * close_price
    invested = shares * close_price
    budget = min(cash * (1.0 - ctx.cash_buffer_pct), max(equity * ctx.max_gross_exposure - invested, 0.0))
    if ctx.single_position_cap_ratio is None:
        return budget
    return min(budget, max(equity * ctx.single_position_cap_ratio - invested, 0.0))


def buy_qty(ctx: CashExecutionContext, *, code: str | None, budget: float, price: float) -> int:
    if not np.isfinite(budget) or budget <= 0 or not is_valid_quote_price(price):
        return 0
    return normalize_buy_qty(code, int(budget // price), lot_size=ctx.lot_size)


def untradable_reason(ctx: CashExecutionContext, *, idx: int, side: str, stock_code: str | None, stock_name: str | None) -> str | None:
    volume = ctx.vol_arr[idx] if ctx.vol_arr is not None else None
    if ctx.cons.enable_no_trade_day and is_no_trade_day(open_price=ctx.open_arr[idx], high_price=ctx.high_arr[idx], low_price=ctx.low_arr[idx], close_price=ctx.close_arr[idx], volume=volume):
        return "no_trade_day"
    if ctx.cons.enable_limit and is_limit_locked(open_price=ctx.open_arr[idx], high_price=ctx.high_arr[idx], low_price=ctx.low_arr[idx], close_price=ctx.close_arr[idx], prev_close=previous_close(ctx, idx), limit_up_pct=ctx.cons.limit_up_pct, limit_down_pct=ctx.cons.limit_down_pct, side=side, stock_code=stock_code, stock_name=stock_name):
        return "limit_locked"
    return None


def skip_order(ctx: CashExecutionContext, *, idx: int, side: str, qty: int, price: float, reason: str, cash: float, shares: int, price_type: str) -> None:
    ctx.append_order_event(idx=idx, side=side, qty=qty, filled_qty=0, price=price, status="skipped", reason=reason, cash_before=cash, cash_after=cash, shares_before=shares, shares_after=shares, exec_price_type=price_type)


__all__ = ["CashExecutionContext", "buy_budget", "buy_qty", "execution_price", "last_valid_mark_price", "previous_close", "resolve_text", "skip_order", "untradable_reason"]
