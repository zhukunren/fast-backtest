"""Slot ownership lifecycle for cash-accounted execution."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

import numpy as np

from core.constants import FLOAT_TOLERANCE
from core.exceptions import DataValidationError

from ..execution_semantics import exit_attempt_price_type
from .cash_execution import (
    _build_context,
    _CashExecutionContext,
    _CashExecutionState,
    _execute_buy,
    _execute_sell,
    _record_unfilled_order,
    _resolve_text,
)
from .cash_quotes import CashQuote, CashQuoteResolver, SlotQuote, SlotQuoteHistory, _IndexedCashQuoteResolver
from .slot_rebalance import CashReentryPoint, finish_cash_steps


def _scheduled_quote(ctx: _CashExecutionContext, idx: int, resolver: CashQuoteResolver | None) -> SlotQuote:
    code = _resolve_text(ctx.stock_code_arr, idx) or None
    date = _resolve_text(ctx.trade_date_arr, idx)
    previous = ctx.prev_close_arr[idx]
    upper, lower = ctx.up_limit_arr[idx], ctx.down_limit_arr[idx]
    reference = resolver(code, date) if resolver is not None and code and date else None
    if reference is not None:
        try:
            resolved = float(reference.previous_close)
        except (TypeError, ValueError):
            pass
        else:
            if np.isfinite(resolved) and resolved > FLOAT_TOLERANCE:
                previous = resolved
            elif getattr(ctx.cons, "require_pre_close", False):
                previous = np.nan
            upper, lower = reference.up_limit, reference.down_limit
    return SlotQuote(
        code,
        date,
        CashQuote(
            open=ctx.open_arr[idx],
            high=ctx.high_arr[idx],
            low=ctx.low_arr[idx],
            close=ctx.close_arr[idx],
            previous_close=previous,
            volume=ctx.vol_arr[idx] if ctx.vol_arr is not None else np.nan,
            stock_name=_resolve_text(ctx.stock_name_arr, idx),
            tradable=True,
            up_limit=upper,
            down_limit=lower,
        ),
    )


def _execution_quote(planned: SlotQuote, state: _CashExecutionState, resolver: CashQuoteResolver | None) -> SlotQuote:
    owner = state.active_stock_code
    if state.shares <= 0 or not owner or owner == planned.stock_code:
        return planned
    if resolver is None:
        raise DataValidationError(
            "slot cash executor detected stock_code switch while a sell is pending or shares remain: "
            f"held={owner!r}, row={planned.stock_code!r}, trade_date={planned.trade_date!r}. "
            "A held-quote resolver is required to preserve slot ownership."
        )
    held = resolver(owner, planned.trade_date)
    if held is None:
        raise DataValidationError(
            f"slot cash executor cannot resolve held stock quote: held={owner!r}, trade_date={planned.trade_date!r}."
        )
    return SlotQuote(owner, planned.trade_date, held)


def _normalize_flat_state(state: _CashExecutionState) -> None:
    if state.shares <= 0:
        state.pending_sell = False
        state.active_stock_code = None


def _ensure_active_stock_code(ctx: _CashExecutionContext, state: _CashExecutionState, row: SlotQuote) -> None:
    if state.shares > 0 and ctx.stock_code_arr is not None and state.active_stock_code is None:
        state.active_stock_code = row.stock_code


def _resolve_execution_flags(
    *, has_position: bool, entry_requested: bool, exit_requested: bool, allow_intraday: bool
) -> tuple[bool, bool, bool]:
    if has_position:
        return False, exit_requested, False
    if not entry_requested:
        return False, False, False
    if not exit_requested or allow_intraday:
        return True, exit_requested, False
    return True, False, True


def _execute_requested_sell(
    ctx: _CashExecutionContext, *, idx: int, row: SlotQuote, state: _CashExecutionState, sell_exec: bool
) -> None:
    if not sell_exec or state.shares <= 0:
        return
    state.last_sell_attempt_date = row.trade_date or state.last_sell_attempt_date
    price_type = exit_attempt_price_type(ctx.default_sell_price_type, pending=state.pending_sell)
    if not row.quote.tradable:
        raw_price = row.quote.open if price_type == "open" else row.quote.close
        _record_unfilled_order(
            ctx,
            row=row,
            side="sell",
            qty=state.shares,
            price=raw_price,
            reason="missing_quote",
            state=state,
            price_type=price_type,
        )
    else:
        _execute_sell(ctx, state=state, idx=idx, row=row, price_type=price_type)
    state.pending_sell = state.shares > 0
    if not state.pending_sell:
        state.active_stock_code = None


def _record_execution_state(
    *, idx: int, state: _CashExecutionState, shares_arr: np.ndarray | None, cash_arr: np.ndarray | None
) -> None:
    if shares_arr is None or cash_arr is None:
        return
    shares_arr[idx] = state.shares
    cash_arr[idx] = state.cash


def iter_cash_execution(
    *,
    open_arr: np.ndarray,
    high_arr: np.ndarray,
    low_arr: np.ndarray,
    close_arr: np.ndarray,
    vol_arr: np.ndarray | None,
    trade_date_arr: np.ndarray | None,
    stock_code_arr: np.ndarray | None,
    stock_name_arr: np.ndarray | None,
    entry: np.ndarray,
    exit_: np.ndarray,
    initial_capital: float,
    allow_intraday: bool,
    buy_timing: str,
    sell_timing: str,
    lot_size: int,
    cash_buffer_pct: float,
    allow_partial_fill: bool,
    cons: Any,
    cfg: Any,
    tc: Any,
    cost_enabled: bool,
    max_single_position_ratio: float | None = None,
    quote_resolver: CashQuoteResolver | None = None,
    collect_arrays: bool = True,
    pre_close_arr: np.ndarray | None = None,
    up_limit_arr: np.ndarray | None = None,
    down_limit_arr: np.ndarray | None = None,
    quote_dates: np.ndarray | None = None,
    synchronize: bool = False,
    stage: int = 0,
) -> Generator[CashReentryPoint, None, dict[str, Any]]:
    n = len(open_arr)
    normalized_sell_timing = str(sell_timing).strip().lower()
    state = _CashExecutionState(cash=float(initial_capital))
    shares_arr = np.zeros(n, dtype=int) if collect_arrays else None
    cash_arr = np.zeros(n, dtype="float64") if collect_arrays else None
    buy_price = np.full(n, np.nan) if collect_arrays else None
    sell_price = np.full(n, np.nan) if collect_arrays else None
    commission_arr = np.zeros(n, dtype="float64") if collect_arrays else None
    stamp_arr = np.zeros(n, dtype="float64") if collect_arrays else None
    slippage_arr = np.zeros(n, dtype="float64") if collect_arrays else None
    total_cost_arr = np.zeros(n, dtype="float64") if collect_arrays else None
    trade_return_arr = np.full(n, np.nan, dtype="float64") if collect_arrays else None
    fill_events: list[dict[str, object]] = []
    order_events: list[dict[str, object]] = []
    suppress_next_entry = False
    cash_transfer = np.zeros(n, dtype="float64") if synchronize else None
    cash_rebalanced = np.zeros(n, dtype=bool) if synchronize else None
    reentry_requested = np.zeros(n, dtype=bool) if synchronize else None
    previous_date = None
    had_position = False
    ctx = _build_context(
        open_arr=open_arr,
        high_arr=high_arr,
        low_arr=low_arr,
        close_arr=close_arr,
        vol_arr=vol_arr,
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
        buy_timing=buy_timing,
        sell_timing=sell_timing,
        lot_size=lot_size,
        cash_buffer_pct=cash_buffer_pct,
        allow_partial_fill=allow_partial_fill,
        cons=cons,
        cfg=cfg,
        tc=tc,
        cost_enabled=cost_enabled,
        max_single_position_ratio=max_single_position_ratio,
        fill_events=fill_events,
        order_events=order_events,
        pre_close_arr=pre_close_arr,
        up_limit_arr=up_limit_arr,
        down_limit_arr=down_limit_arr,
    )
    scheduled_resolver = quote_resolver
    if isinstance(quote_resolver, _IndexedCashQuoteResolver) and quote_dates is not None and stock_code_arr is not None:
        ctx.prev_close_arr, ctx.up_limit_arr, ctx.down_limit_arr = quote_resolver.scheduled_columns(
            stock_code_arr,
            quote_dates,
            ctx.prev_close_arr,
            ctx.up_limit_arr,
            ctx.down_limit_arr,
            require_pre_close=bool(getattr(cons, "require_pre_close", False)),
        )
        scheduled_resolver = None

    history = SlotQuoteHistory(
        {
            "open": open_arr,
            "high": high_arr,
            "low": low_arr,
            "close": close_arr,
            "volume": vol_arr,
            "stock_code": stock_code_arr,
            "stock_name": stock_name_arr,
        },
        previous_close=ctx.prev_close_arr,
        up_limit=ctx.up_limit_arr,
        down_limit=ctx.down_limit_arr,
        collect_arrays=collect_arrays,
        report_quotes=collect_arrays and quote_resolver is not None,
    )
    schedule = getattr(cfg, "corporate_actions", None)
    action_account = None
    receivables = None
    if (
        schedule is not None
        and stock_code_arr is not None
        and not set(schedule.dates_by_code).isdisjoint(stock_code_arr)
    ):
        from ..corporate_actions import CorporateActionAccount

        action_account = CorporateActionAccount(schedule)
        if collect_arrays:
            receivables = np.zeros(n, dtype="float64")

    def apply_entitlement(event, bonus):
        if state.active_stock_code != event.code:
            raise DataValidationError("registered share entitlement belongs to a different slot holding")
        state.shares += bonus
        state.cycle_sell_cash += float(event.dividend(action_account.registered[event.event_id]))
        if np.isfinite(history.last_mark):
            history.last_mark = (history.last_mark - float(event.cash)) / (1.0 + float(event.bonus))

    for idx in range(n):
        if action_account is not None:
            action_day = _resolve_text(trade_date_arr, idx)
            state.cash += action_account.open_day(action_day, apply_entitlement)
            state.receivable = float(action_account.receivable)
            state.locked_shares = action_account.locked.get(state.active_stock_code, 0)
        if synchronize:
            trade_date = _resolve_text(trade_date_arr, idx)
            if trade_date != previous_date:
                end = idx + 1
                while end < n and _resolve_text(trade_date_arr, end) == trade_date:
                    end += 1
                requested = bool(entry[idx + int(suppress_next_entry) : end].any())
                point = CashReentryPoint(
                    trade_date, state.cash, state.shares == 0, requested, stage=stage, had_position=had_position
                )
                yield point
                state.cash = point.cash
                assert cash_transfer is not None and cash_rebalanced is not None and reentry_requested is not None
                cash_transfer[idx] = point.transfer
                cash_rebalanced[idx] = point.rebalanced
                reentry_requested[idx] = requested
                previous_date = trade_date
                had_position = False
        _normalize_flat_state(state)
        planned = _scheduled_quote(ctx, idx, scheduled_resolver)
        row = _execution_quote(planned, state, quote_resolver)
        displaced = row.stock_code != planned.stock_code
        _ensure_active_stock_code(ctx, state, row)
        entry_requested = bool(entry[idx]) and not suppress_next_entry and not displaced
        exit_owner = None
        if stock_code_arr is not None:
            signal_idx = idx - 1 if normalized_sell_timing == "next_open" else idx
            if signal_idx >= 0:
                exit_owner = stock_code_arr[signal_idx]
        exit_requested = state.pending_sell or (
            bool(exit_[idx]) and (stock_code_arr is None or exit_owner == row.stock_code)
        )
        repeated_sell_date = (
            state.pending_sell and bool(row.trade_date) and state.last_sell_attempt_date == row.trade_date
        )
        if exit_requested and not allow_intraday and row.trade_date and row.trade_date == state.last_buy_date:
            state.pending_sell = True
            exit_requested = False
        buy_exec, sell_exec, pending_sell_on_buy = _resolve_execution_flags(
            has_position=state.shares > 0,
            entry_requested=entry_requested,
            exit_requested=exit_requested and not repeated_sell_date,
            allow_intraday=allow_intraday,
        )
        if buy_exec:
            filled = _execute_buy(ctx, state=state, idx=idx, row=row)
            if filled:
                state.last_buy_date = row.trade_date
                state.pending_sell = pending_sell_on_buy
        if synchronize:
            had_position = had_position or state.shares > 0
        _execute_requested_sell(ctx, idx=idx, row=row, state=state, sell_exec=sell_exec)
        retained = displaced and state.shares > 0
        # The closing report returns to the plan on the day the old holding is fully sold.
        history.record(idx, row if retained else planned, retained=retained)
        suppress_next_entry = retained and ctx.buy_timing == "next_open"
        if action_account is not None:
            if idx + 1 == n or _resolve_text(trade_date_arr, idx + 1) != action_day:
                state.cash += action_account.close_day(
                    action_day, lambda code: state.shares if code == state.active_stock_code else 0
                )
            if receivables is not None:
                receivables[idx] = float(action_account.receivable)
        _record_execution_state(idx=idx, state=state, shares_arr=shares_arr, cash_arr=cash_arr)

    last_mark = history.last_mark
    if not collect_arrays:
        marked_position_value = state.shares * last_mark if np.isfinite(last_mark) else 0.0
        return {
            "final_equity": state.cash
            + marked_position_value
            + (float(action_account.receivable) if action_account else 0.0)
        }
    if state.shares > 0 and state.cycle_buy_cash > FLOAT_TOLERANCE and np.isfinite(last_mark):
        assert trade_return_arr is not None
        marked_value = state.cycle_sell_cash + state.shares * last_mark
        trade_return_arr[-1] = marked_value / state.cycle_buy_cash - 1.0

    return {
        "shares": shares_arr,
        "cash": cash_arr,
        "buy_price": buy_price,
        "sell_price": sell_price,
        "commission": commission_arr,
        "stamp_tax": stamp_arr,
        "slippage_cost": slippage_arr,
        "total_cost": total_cost_arr,
        "trade_return": trade_return_arr,
        "fill_events": fill_events,
        "order_events": order_events,
        "prev_close_arr": history.previous_close,
        "up_limit_arr": history.up_limit,
        "down_limit_arr": history.down_limit,
        "suppressed_signal_indices": list(history.held_rows),
        "quote_columns": history.quote_columns(),
        "mark_price": history.marks,
        **(
            {"cash_receivable": receivables, "corporate_actions": tuple(action_account.journal)}
            if action_account
            else {}
        ),
        **(
            {"cash_transfer": cash_transfer, "cash_rebalanced": cash_rebalanced, "reentry_requested": reentry_requested}
            if synchronize
            else {}
        ),
    }


def simulate_cash_execution(**kwargs: Any) -> dict[str, Any]:
    return finish_cash_steps(iter_cash_execution(**kwargs))


__all__ = ["simulate_cash_execution"]
