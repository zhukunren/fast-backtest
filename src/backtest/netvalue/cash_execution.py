"""Cash order preparation, execution and rejection for slot-like accounts."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from core.constants import FLOAT_TOLERANCE
from trading.lot_rules import buy_qty_for_budget

from ..constraints import check_execution_quote, volume_limited_qty
from ..costs import ExecutionCost, apply_slippage, calculate_execution_cost, cash_can_settle, fit_buy_execution_to_cash
from ..ledger_contracts import FillEvent, OrderIntent, OrderStatus, Side
from .cash_quotes import SlotQuote
from .cost_helpers import _require_portfolio_fraction
from .quote_utils import build_last_valid_mark_prices, is_valid_quote_price


def last_valid_mark_price(
    open_arr: np.ndarray, close_arr: np.ndarray, *, stock_codes: np.ndarray | None = None
) -> float | None:
    marks = build_last_valid_mark_prices(open_arr, close_arr, stock_codes=stock_codes)
    if len(marks) == 0:
        return None
    price = marks[-1]
    return float(price) if is_valid_quote_price(price) else None


def _execution_price(raw_price: float, *, side: Side, slippage_bps: float) -> float | None:
    if not is_valid_quote_price(raw_price):
        return None
    try:
        price = apply_slippage(float(raw_price), side, slippage_bps)
    except (ArithmeticError, TypeError, ValueError, OverflowError):
        return None
    return float(price) if is_valid_quote_price(price) else None


def _resolve_text(values: np.ndarray | None, idx: int) -> str:
    if values is None or idx < 0 or idx >= len(values):
        return ""
    return _text_value(values[idx])


def _text_value(value: object) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    return "" if not text or text.lower() == "nan" else text


@dataclass(slots=True)
class _CashExecutionState:
    cash: float
    shares: int = 0
    pending_sell: bool = False
    active_stock_code: str | None = None
    cycle_buy_cash: float = 0.0
    cycle_sell_cash: float = 0.0
    last_buy_date: str = ""
    last_sell_attempt_date: str | None = None
    locked_shares: int = 0
    receivable: float = 0.0


@dataclass(slots=True)
class _CashExecutionContext:
    open_arr: np.ndarray
    high_arr: np.ndarray
    low_arr: np.ndarray
    close_arr: np.ndarray
    vol_arr: np.ndarray | None
    prev_close_arr: np.ndarray
    up_limit_arr: np.ndarray
    down_limit_arr: np.ndarray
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

    def settle_fill(
        self,
        state: _CashExecutionState,
        *,
        idx: int,
        row: SlotQuote,
        execution: ExecutionCost,
        requested_qty: int,
        price_type: str,
    ) -> None:
        buying = execution.side == "buy"
        cash_after = state.cash + execution.cash_delta
        shares_after = state.shares + execution.qty if buying else state.shares - execution.qty
        self._record_execution(
            idx=idx,
            row=row,
            execution=execution,
            requested_qty=requested_qty,
            cash_before=state.cash,
            cash_after=cash_after,
            shares_before=state.shares,
            shares_after=shares_after,
            exec_price_type=price_type,
        )
        if buying:
            if state.shares <= 0:
                state.cycle_buy_cash = 0.0
                state.cycle_sell_cash = 0.0
                state.active_stock_code = row.stock_code
            state.cycle_buy_cash += execution.cash_required
        else:
            proceeds = state.cycle_sell_cash + execution.cash_delta
            if shares_after <= 0 and state.cycle_buy_cash > FLOAT_TOLERANCE:
                if self.collect_arrays:
                    assert self.trade_return_arr is not None
                    self.trade_return_arr[idx] = proceeds / state.cycle_buy_cash - 1.0
                state.cycle_buy_cash = 0.0
                state.cycle_sell_cash = 0.0
            else:
                state.cycle_sell_cash = proceeds
        state.cash = cash_after
        state.shares = shares_after

    def _record_execution(
        self,
        *,
        idx: int,
        row: SlotQuote,
        execution: ExecutionCost,
        requested_qty: int,
        cash_before: float,
        cash_after: float,
        shares_before: int,
        shares_after: int,
        exec_price_type: str,
    ) -> None:
        if not self.collect_arrays:
            return
        prices = self.buy_price if execution.side == "buy" else self.sell_price
        assert prices is not None
        assert self.commission_arr is not None
        assert self.stamp_arr is not None
        assert self.slippage_arr is not None
        assert self.total_cost_arr is not None
        prices[idx] = execution.execution_price
        # A buy and an allowed intraday sell both contribute fees to this row.
        self.commission_arr[idx] += execution.commission
        self.stamp_arr[idx] += execution.stamp_tax
        self.slippage_arr[idx] += execution.slippage_cost
        self.total_cost_arr[idx] += execution.total_cost
        self.fill_event_seq += 1
        event = FillEvent(
            order_id=f"slot_fill_{self.fill_event_seq}",
            trade_date=row.trade_date,
            stock_code=row.stock_code or "",
            side=execution.side,
            qty=execution.qty,
            price=execution.execution_price,
            commission=execution.commission,
            stamp_tax=execution.stamp_tax,
            slippage_cost=execution.slippage_cost,
            total_cost=execution.total_cost,
            cash_delta=float(cash_after) - float(cash_before),
            cash_before=float(cash_before),
            cash_after=float(cash_after),
            source="strategy",
            exec_price_type=exec_price_type,
        )
        record = event.to_record()
        record.update(
            {
                "_slot_event_seq": self.fill_event_seq,
                "stock_name": _text_value(row.quote.stock_name) if self.stock_name_arr is not None else "",
                "shares_before": int(shares_before),
                "shares_after": int(shares_after),
            }
        )
        self.fill_events.append(record)
        self.append_order_event(
            row=row,
            side=execution.side,
            qty=requested_qty,
            filled_qty=execution.qty,
            price=execution.execution_price,
            status="filled",
            reason="partial_fill" if execution.qty < requested_qty else "",
            cash_before=cash_before,
            cash_after=cash_after,
            shares_before=shares_before,
            shares_after=shares_after,
            exec_price_type=exec_price_type,
        )

    def append_order_event(
        self,
        *,
        row: SlotQuote,
        side: Side,
        qty: int,
        filled_qty: int,
        price: float,
        status: OrderStatus,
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
            trade_date=row.trade_date,
            stock_code=row.stock_code or "",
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
                "stock_name": _text_value(row.quote.stock_name) if self.stock_name_arr is not None else "",
                "cash_before": float(cash_before),
                "cash_after": float(cash_after),
                "shares_before": int(shares_before),
                "shares_after": int(shares_after),
            }
        )
        self.order_events.append(record)


def _buy_budget(
    ctx: _CashExecutionContext, *, cash: float, shares: int, close_price: float, receivable: float = 0.0
) -> float:
    if not np.isfinite(cash) or cash <= 0:
        return 0.0
    if shares > 0 and not is_valid_quote_price(close_price):
        return 0.0
    close_price = close_price if shares > 0 else 0.0
    equity = cash + shares * close_price + receivable
    invested = shares * close_price
    budget = min(cash * (1.0 - ctx.cash_buffer_pct), max(equity * ctx.max_gross_exposure - invested, 0.0))
    if ctx.single_position_cap_ratio is None:
        return budget
    return min(budget, max(equity * ctx.single_position_cap_ratio - invested, 0.0))


def _is_untradable(ctx: _CashExecutionContext, *, row: SlotQuote, price: float, side: Side) -> str | None:
    quote = row.quote
    allowed, reason = check_execution_quote(
        price=price,
        volume=quote.volume,
        prev_close=quote.previous_close if is_valid_quote_price(quote.previous_close) else None,
        constraints=ctx.cons,
        side=side,
        stock_code=row.stock_code,
        stock_name=quote.stock_name,
        up_limit=quote.up_limit,
        down_limit=quote.down_limit,
    )
    return None if allowed else reason


def _record_unfilled_order(
    ctx: _CashExecutionContext,
    *,
    row: SlotQuote,
    side: Side,
    qty: int,
    price: float,
    reason: str,
    state: _CashExecutionState,
    price_type: str,
    status: OrderStatus = "skipped",
) -> None:
    ctx.append_order_event(
        row=row,
        side=side,
        qty=qty,
        filled_qty=0,
        price=price,
        status=status,
        reason=reason,
        cash_before=state.cash,
        cash_after=state.cash,
        shares_before=state.shares,
        shares_after=state.shares,
        exec_price_type=price_type,
    )


def _execute_buy(ctx: _CashExecutionContext, *, idx: int, row: SlotQuote, state: _CashExecutionState) -> bool:
    price_type = "close" if ctx.buy_timing == "signal_close" else "open"
    raw_price = row.quote.close if ctx.buy_timing == "signal_close" else row.quote.open
    exec_price = _execution_price(raw_price, side="buy", slippage_bps=ctx.tc.slippage_bps if ctx.cost_enabled else 0.0)
    if exec_price is None:
        _record_unfilled_order(
            ctx, row=row, side="buy", qty=0, price=raw_price, reason="invalid_price", state=state, price_type=price_type
        )
        return False

    budget = _buy_budget(ctx, cash=state.cash, shares=state.shares, close_price=raw_price, receivable=state.receivable)
    requested_qty = buy_qty_for_budget(row.stock_code, budget=budget, sizing_price=exec_price, lot_size=ctx.lot_size)
    rejection = _is_untradable(ctx, row=row, price=raw_price, side="buy")
    if rejection:
        _record_unfilled_order(
            ctx,
            row=row,
            side="buy",
            qty=requested_qty,
            price=exec_price,
            reason=rejection,
            state=state,
            price_type=price_type,
        )
        return False

    qty = volume_limited_qty(
        requested_qty,
        volume=row.quote.volume,
        constraints=ctx.cons,
        lot_size=ctx.lot_size,
        stock_code=row.stock_code,
        side="buy",
    )
    if qty <= 0:
        if requested_qty > 0:
            reason = "volume_limit"
        else:
            reason = "below_lot_size" if budget > 0 else "qty<=0"
        _record_unfilled_order(
            ctx,
            row=row,
            side="buy",
            qty=requested_qty,
            price=exec_price,
            reason=reason,
            state=state,
            price_type=price_type,
        )
        return False

    requested_qty = int(qty)
    proposed_execution = calculate_execution_cost(
        raw_price, side="buy", qty=qty, cfg=ctx.cfg, cost_enabled=ctx.cost_enabled, execution_price=exec_price
    )
    execution = (
        fit_buy_execution_to_cash(
            proposed_execution,
            cash=state.cash,
            lot_size=ctx.lot_size,
            allow_partial_fill=ctx.allow_partial_fill and state.cash > FLOAT_TOLERANCE,
            cfg=ctx.cfg,
            cost_enabled=ctx.cost_enabled,
            stock_code=row.stock_code,
        )
        if proposed_execution is not None
        else None
    )
    if execution is None:
        _record_unfilled_order(
            ctx,
            row=row,
            side="buy",
            qty=requested_qty,
            price=exec_price,
            reason="notional<=0" if proposed_execution is None else "insufficient_cash",
            state=state,
            price_type=price_type,
            status="rejected",
        )
        return False

    ctx.settle_fill(state, idx=idx, row=row, execution=execution, requested_qty=requested_qty, price_type=price_type)
    return True


def _execute_sell(
    ctx: _CashExecutionContext, *, idx: int, row: SlotQuote, state: _CashExecutionState, price_type: str
) -> None:
    raw_price = row.quote.open if price_type == "open" else row.quote.close
    exec_price = _execution_price(raw_price, side="sell", slippage_bps=ctx.tc.slippage_bps if ctx.cost_enabled else 0.0)
    if exec_price is None:
        _record_unfilled_order(
            ctx,
            row=row,
            side="sell",
            qty=state.shares,
            price=raw_price,
            reason="invalid_price",
            state=state,
            price_type=price_type,
        )
        return

    rejection = _is_untradable(ctx, row=row, price=raw_price, side="sell")
    if rejection:
        _record_unfilled_order(
            ctx,
            row=row,
            side="sell",
            qty=state.shares,
            price=raw_price,
            reason=rejection,
            state=state,
            price_type=price_type,
        )
        return

    requested_qty = int(state.shares)
    available_qty = requested_qty - state.locked_shares
    if available_qty <= 0:
        _record_unfilled_order(
            ctx,
            row=row,
            side="sell",
            qty=requested_qty,
            price=raw_price,
            reason="corporate_action_lock",
            state=state,
            price_type=price_type,
        )
        return
    qty = volume_limited_qty(
        available_qty,
        volume=row.quote.volume,
        constraints=ctx.cons,
        lot_size=ctx.lot_size,
        stock_code=row.stock_code,
        side="sell",
        position_qty=state.shares,
    )
    if qty <= 0:
        _record_unfilled_order(
            ctx,
            row=row,
            side="sell",
            qty=requested_qty,
            price=exec_price,
            reason="volume_limit",
            state=state,
            price_type=price_type,
        )
        return

    execution = calculate_execution_cost(
        raw_price, side="sell", qty=qty, cfg=ctx.cfg, cost_enabled=ctx.cost_enabled, execution_price=exec_price
    )
    if execution is None or not cash_can_settle(state.cash, execution.cash_delta):
        _record_unfilled_order(
            ctx,
            row=row,
            side="sell",
            qty=requested_qty,
            price=exec_price,
            reason="notional<=0" if execution is None else "insufficient_cash_for_fees",
            state=state,
            price_type=price_type,
            status="rejected",
        )
        return

    ctx.settle_fill(state, idx=idx, row=row, execution=execution, requested_qty=requested_qty, price_type=price_type)


def _build_context(
    *,
    open_arr: np.ndarray,
    high_arr: np.ndarray,
    low_arr: np.ndarray,
    close_arr: np.ndarray,
    vol_arr: np.ndarray | None,
    trade_date_arr: np.ndarray | None,
    stock_code_arr: np.ndarray | None,
    stock_name_arr: np.ndarray | None,
    buy_price: np.ndarray | None,
    sell_price: np.ndarray | None,
    commission_arr: np.ndarray | None,
    stamp_arr: np.ndarray | None,
    slippage_arr: np.ndarray | None,
    total_cost_arr: np.ndarray | None,
    trade_return_arr: np.ndarray | None,
    collect_arrays: bool,
    buy_timing: str,
    sell_timing: str,
    lot_size: int,
    cash_buffer_pct: float,
    allow_partial_fill: bool,
    cons: Any,
    cfg: Any,
    tc: Any,
    cost_enabled: bool,
    max_single_position_ratio: float | None,
    fill_events: list[dict[str, object]],
    order_events: list[dict[str, object]],
    pre_close_arr: np.ndarray | None = None,
    up_limit_arr: np.ndarray | None = None,
    down_limit_arr: np.ndarray | None = None,
) -> _CashExecutionContext:
    prev_close_arr: NDArray[np.float64] = np.empty(len(close_arr), dtype="float64")
    if len(close_arr) > 0:
        prev_close_arr[0] = np.nan
    if len(close_arr) > 1:
        prev_close_arr[1:] = close_arr[:-1]
        if stock_code_arr is not None:
            # A preceding row for another security is not this security's previous close.
            prev_close_arr[1:][stock_code_arr[1:] != stock_code_arr[:-1]] = np.nan
    if bool(getattr(cons, "require_pre_close", False)):
        prev_close_arr[:] = np.nan
    if pre_close_arr is not None:
        supplied = np.asarray(pre_close_arr, dtype="float64")
        if len(supplied) != len(close_arr):
            raise ValueError("pre_close_arr and close_arr must have the same length")
        valid_supplied = np.isfinite(supplied) & (supplied > FLOAT_TOLERANCE)
        prev_close_arr[valid_supplied] = supplied[valid_supplied]
    for name, values in (("up_limit_arr", up_limit_arr), ("down_limit_arr", down_limit_arr)):
        if values is not None and (np.ndim(values) != 1 or len(values) != len(close_arr)):
            raise ValueError(f"{name} and close_arr must be aligned one-dimensional arrays")
    return _CashExecutionContext(
        open_arr=open_arr,
        high_arr=high_arr,
        low_arr=low_arr,
        close_arr=close_arr,
        vol_arr=vol_arr,
        prev_close_arr=prev_close_arr,
        up_limit_arr=np.asarray(up_limit_arr, dtype="float64")
        if up_limit_arr is not None
        else np.full(len(close_arr), np.nan),
        down_limit_arr=np.asarray(down_limit_arr, dtype="float64")
        if down_limit_arr is not None
        else np.full(len(close_arr), np.nan),
        trade_date_arr=trade_date_arr,
        stock_code_arr=stock_code_arr,
        stock_name_arr=stock_name_arr,
        buy_price=buy_price,
        sell_price=sell_price,
        commission_arr=commission_arr,
        stamp_arr=stamp_arr,
        slippage_arr=slippage_arr,
        total_cost_arr=total_cost_arr,
        trade_return_arr=trade_return_arr,
        collect_arrays=collect_arrays,
        buy_timing=str(buy_timing).strip().lower() or "next_open",
        sell_timing=str(sell_timing).strip().lower(),
        lot_size=lot_size,
        cash_buffer_pct=cash_buffer_pct,
        allow_partial_fill=allow_partial_fill,
        max_gross_exposure=_require_portfolio_fraction(
            getattr(cfg.portfolio, "max_gross_exposure", 1.0), name="portfolio.max_gross_exposure"
        ),
        single_position_cap_ratio=(None if max_single_position_ratio is None else float(max_single_position_ratio)),
        cons=cons,
        cfg=cfg,
        tc=tc,
        cost_enabled=cost_enabled,
        fill_events=fill_events,
        order_events=order_events,
    )
