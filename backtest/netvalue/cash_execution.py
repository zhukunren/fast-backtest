"""Performance-sensitive cash execution for slot-like net-value engines."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import numpy as np

from core.constants import FLOAT_TOLERANCE
from core.exceptions import DataValidationError
from trading.lot_rules import normalize_buy_qty

from ..constraints import is_limit_locked, is_no_trade_day, max_trade_qty
from ..costs import apply_slippage
from .cost_helpers import _calc_order_costs, _max_affordable_buy_qty, _require_portfolio_fraction


def _resolve_text(values: np.ndarray | None, idx: int) -> str:
    if values is None or idx < 0 or idx >= len(values):
        return ""
    value = values[idx]
    if value is None:
        return ""
    text = str(value).strip()
    return "" if not text or text.lower() == "nan" else text


@dataclass(slots=True)
class _CashExecutionContext:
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
        self.fill_events.append(
            {
                "_slot_event_seq": self.fill_event_seq,
                "trade_date": _resolve_text(self.trade_date_arr, idx),
                "stock_code": _resolve_text(self.stock_code_arr, idx),
                "stock_name": _resolve_text(self.stock_name_arr, idx),
                "side": str(side),
                "qty": int(qty),
                "price": float(exec_price),
                "commission": float(commission),
                "stamp_tax": float(stamp_tax),
                "slippage_cost": float(slippage_cost),
                "total_cost": float(total_cost),
                "cash_delta": float(cash_after) - float(cash_before),
                "cash_before": float(cash_before),
                "cash_after": float(cash_after),
                "shares_before": int(shares_before),
                "shares_after": int(shares_after),
                "exec_price_type": str(exec_price_type),
                "source": "strategy",
                "note": str(note or ""),
            }
        )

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
        self.order_events.append(
            {
                "_slot_event_seq": self.order_event_seq,
                "trade_date": _resolve_text(self.trade_date_arr, idx),
                "stock_code": _resolve_text(self.stock_code_arr, idx),
                "stock_name": _resolve_text(self.stock_name_arr, idx),
                "side": str(side),
                "qty": int(max(qty, 0)),
                "filled_qty": int(max(filled_qty, 0)),
                "price": float(price),
                "status": str(status),
                "reason": str(reason or ""),
                "cash_before": float(cash_before),
                "cash_after": float(cash_after),
                "shares_before": int(shares_before),
                "shares_after": int(shares_after),
                "exec_price_type": str(exec_price_type),
                "source": "strategy",
                "note": str(note or ""),
            }
        )


def _previous_close(ctx: _CashExecutionContext, idx: int) -> float | None:
    value = ctx.prev_close_arr[idx]
    return None if isinstance(value, float) and np.isnan(value) else value


def _buy_budget(ctx: _CashExecutionContext, *, cash: float, shares: int, close_price: float) -> float:
    equity = cash + shares * close_price
    invested = shares * close_price
    remaining_target = max(equity * ctx.max_gross_exposure - invested, 0.0)
    budget = min(cash * (1.0 - ctx.cash_buffer_pct), remaining_target)
    if ctx.single_position_cap_ratio is None:
        return budget
    remaining_cap = max(equity * ctx.single_position_cap_ratio - invested, 0.0)
    return min(budget, remaining_cap)


def _buy_qty(ctx: _CashExecutionContext, *, code: str | None, budget: float, price: float) -> int:
    if budget <= 0 or price <= 0:
        return 0
    return normalize_buy_qty(code, int(budget // price), lot_size=ctx.lot_size)


def _is_untradable(
    ctx: _CashExecutionContext,
    *,
    idx: int,
    side: str,
    stock_code: str | None,
    stock_name: str | None,
) -> str | None:
    volume = ctx.vol_arr[idx] if ctx.vol_arr is not None else None
    if ctx.cons.enable_no_trade_day and is_no_trade_day(
        open_price=ctx.open_arr[idx],
        high_price=ctx.high_arr[idx],
        low_price=ctx.low_arr[idx],
        close_price=ctx.close_arr[idx],
        volume=volume,
    ):
        return "no_trade_day"
    if ctx.cons.enable_limit and is_limit_locked(
        open_price=ctx.open_arr[idx],
        high_price=ctx.high_arr[idx],
        low_price=ctx.low_arr[idx],
        close_price=ctx.close_arr[idx],
        prev_close=_previous_close(ctx, idx),
        limit_up_pct=ctx.cons.limit_up_pct,
        limit_down_pct=ctx.cons.limit_down_pct,
        side=side,
        stock_code=stock_code,
        stock_name=stock_name,
    ):
        return "limit_locked"
    return None


def _skip_order(
    ctx: _CashExecutionContext,
    *,
    idx: int,
    side: str,
    qty: int,
    price: float,
    reason: str,
    cash: float,
    shares: int,
    price_type: str,
) -> None:
    ctx.append_order_event(
        idx=idx,
        side=side,
        qty=qty,
        filled_qty=0,
        price=price,
        status="skipped",
        reason=reason,
        cash_before=cash,
        cash_after=cash,
        shares_before=shares,
        shares_after=shares,
        exec_price_type=price_type,
    )


def _execute_buy(
    ctx: _CashExecutionContext,
    *,
    idx: int,
    stock_code: str | None,
    stock_name: str | None,
    cash: float,
    shares: int,
    cycle_buy_cash: float,
    cycle_sell_cash: float,
    active_stock_code: str | None,
) -> tuple[float, int, float, float, str | None, bool]:
    price_type = "close" if ctx.buy_timing == "signal_close" else "open"
    raw_price = ctx.close_arr[idx] if ctx.buy_timing == "signal_close" else ctx.open_arr[idx]
    exec_price = apply_slippage(raw_price, "buy", ctx.tc.slippage_bps if ctx.cost_enabled else 0.0)
    budget = _buy_budget(ctx, cash=cash, shares=shares, close_price=ctx.close_arr[idx])
    requested_qty = _buy_qty(ctx, code=stock_code, budget=budget, price=exec_price)
    rejection = _is_untradable(
        ctx,
        idx=idx,
        side="buy",
        stock_code=stock_code,
        stock_name=stock_name,
    )
    if rejection:
        _skip_order(
            ctx,
            idx=idx,
            side="buy",
            qty=requested_qty,
            price=exec_price,
            reason=rejection,
            cash=cash,
            shares=shares,
            price_type=price_type,
        )
        return cash, shares, cycle_buy_cash, cycle_sell_cash, active_stock_code, False

    qty = requested_qty
    if ctx.cons.enable_volume_limit and ctx.vol_arr is not None:
        max_qty = max_trade_qty(
            volume=ctx.vol_arr[idx],
            participation_rate=float(ctx.cons.max_participation_rate),
            lot_size=ctx.lot_size,
            stock_code=stock_code,
            side="buy",
        )
        qty = min(qty, max_qty) if max_qty > 0 else 0
    if requested_qty > 0 and qty <= 0 and ctx.cons.enable_volume_limit and ctx.vol_arr is not None:
        _skip_order(
            ctx,
            idx=idx,
            side="buy",
            qty=requested_qty,
            price=exec_price,
            reason="volume_limit",
            cash=cash,
            shares=shares,
            price_type=price_type,
        )
    elif requested_qty <= 0:
        reason = "below_lot_size" if budget > 0 and exec_price > 0 else "qty<=0"
        _skip_order(
            ctx,
            idx=idx,
            side="buy",
            qty=0,
            price=exec_price,
            reason=reason,
            cash=cash,
            shares=shares,
            price_type=price_type,
        )
    if qty <= 0:
        return cash, shares, cycle_buy_cash, cycle_sell_cash, active_stock_code, False

    requested_qty = int(qty)
    costs = _calc_order_costs(
        qty=qty,
        exec_price=exec_price,
        raw_price=raw_price,
        side="buy",
        cfg=ctx.cfg,
        cost_enabled=ctx.cost_enabled,
    )
    notional, slippage_cost, commission, stamp_tax, total_cost = costs
    needed = notional + total_cost
    if needed > cash and ctx.allow_partial_fill:
        affordable = _max_affordable_buy_qty(
            cash=cash,
            qty_limit=qty,
            lot_size=ctx.lot_size,
            exec_price=exec_price,
            open_price=raw_price,
            cfg=ctx.cfg,
            cost_enabled=ctx.cost_enabled,
            stock_code=stock_code,
        )
        qty, notional, slippage_cost, commission, stamp_tax, total_cost = affordable
        needed = notional + total_cost if qty > 0 else 0.0
    elif needed > cash:
        ctx.append_order_event(
            idx=idx,
            side="buy",
            qty=requested_qty,
            filled_qty=0,
            price=exec_price,
            status="rejected",
            reason="insufficient_cash",
            cash_before=cash,
            cash_after=cash,
            shares_before=shares,
            shares_after=shares,
            exec_price_type=price_type,
        )
    if needed <= 0 or needed > cash or qty <= 0:
        if requested_qty > 0 and ctx.allow_partial_fill and qty <= 0:
            ctx.append_order_event(
                idx=idx,
                side="buy",
                qty=requested_qty,
                filled_qty=0,
                price=exec_price,
                status="rejected",
                reason="insufficient_cash",
                cash_before=cash,
                cash_after=cash,
                shares_before=shares,
                shares_after=shares,
                exec_price_type=price_type,
            )
        return cash, shares, cycle_buy_cash, cycle_sell_cash, active_stock_code, False

    cash_before = cash
    shares_before = shares
    if shares <= 0:
        cycle_buy_cash = 0.0
        cycle_sell_cash = 0.0
    cash -= needed
    shares += qty
    cycle_buy_cash += needed
    if ctx.collect_arrays:
        assert ctx.buy_price is not None
        assert ctx.commission_arr is not None
        assert ctx.stamp_arr is not None
        assert ctx.slippage_arr is not None
        assert ctx.total_cost_arr is not None
        ctx.buy_price[idx] = exec_price
        ctx.commission_arr[idx] = commission
        ctx.stamp_arr[idx] = stamp_tax
        ctx.slippage_arr[idx] = slippage_cost
        ctx.total_cost_arr[idx] = total_cost
    ctx.append_fill_event(
        idx=idx,
        side="buy",
        qty=qty,
        exec_price=exec_price,
        commission=commission,
        stamp_tax=stamp_tax,
        slippage_cost=slippage_cost,
        total_cost=total_cost,
        cash_before=cash_before,
        cash_after=cash,
        shares_before=shares_before,
        shares_after=shares,
        exec_price_type=price_type,
    )
    if shares_before <= 0:
        active_stock_code = stock_code
    ctx.append_order_event(
        idx=idx,
        side="buy",
        qty=requested_qty,
        filled_qty=qty,
        price=exec_price,
        status="filled",
        reason="partial_fill" if qty < requested_qty else "",
        cash_before=cash_before,
        cash_after=cash,
        shares_before=shares_before,
        shares_after=shares,
        exec_price_type=price_type,
    )
    return cash, shares, cycle_buy_cash, cycle_sell_cash, active_stock_code, True


def _execute_sell(
    ctx: _CashExecutionContext,
    *,
    idx: int,
    stock_code: str | None,
    stock_name: str | None,
    cash: float,
    shares: int,
    pending_sell: bool,
    pending_sell_price_type: str,
    active_stock_code: str | None,
    cycle_buy_cash: float,
    cycle_sell_cash: float,
) -> tuple[float, int, bool, str, str | None, float, float]:
    price_type = pending_sell_price_type if pending_sell else ctx.default_sell_price_type
    raw_price = ctx.open_arr[idx] if price_type == "open" else ctx.close_arr[idx]
    rejection = _is_untradable(
        ctx,
        idx=idx,
        side="sell",
        stock_code=stock_code,
        stock_name=stock_name,
    )
    if rejection:
        _skip_order(
            ctx,
            idx=idx,
            side="sell",
            qty=shares,
            price=raw_price,
            reason=rejection,
            cash=cash,
            shares=shares,
            price_type=price_type,
        )
        return cash, shares, True, "open", active_stock_code, cycle_buy_cash, cycle_sell_cash

    exec_price = apply_slippage(raw_price, "sell", ctx.tc.slippage_bps if ctx.cost_enabled else 0.0)
    requested_qty = int(shares)
    qty = shares
    if ctx.cons.enable_volume_limit and ctx.vol_arr is not None:
        max_qty = max_trade_qty(
            volume=ctx.vol_arr[idx],
            participation_rate=float(ctx.cons.max_participation_rate),
            lot_size=ctx.lot_size,
            stock_code=stock_code,
            side="sell",
            position_qty=shares,
        )
        qty = min(qty, max_qty) if max_qty > 0 else 0
    if qty <= 0:
        _skip_order(
            ctx,
            idx=idx,
            side="sell",
            qty=requested_qty,
            price=exec_price,
            reason="volume_limit",
            cash=cash,
            shares=shares,
            price_type=price_type,
        )
        return cash, shares, True, "open", active_stock_code, cycle_buy_cash, cycle_sell_cash

    cash_before = cash
    shares_before = shares
    notional, slippage_cost, commission, stamp_tax, total_cost = _calc_order_costs(
        qty=qty,
        exec_price=exec_price,
        raw_price=raw_price,
        side="sell",
        cfg=ctx.cfg,
        cost_enabled=ctx.cost_enabled,
    )
    cash += notional - total_cost
    cycle_sell_cash += notional - total_cost
    shares -= qty
    if ctx.collect_arrays:
        assert ctx.sell_price is not None
        assert ctx.commission_arr is not None
        assert ctx.stamp_arr is not None
        assert ctx.slippage_arr is not None
        assert ctx.total_cost_arr is not None
        ctx.sell_price[idx] = exec_price
        ctx.commission_arr[idx] += commission
        ctx.stamp_arr[idx] += stamp_tax
        ctx.slippage_arr[idx] += slippage_cost
        ctx.total_cost_arr[idx] += total_cost
    ctx.append_fill_event(
        idx=idx,
        side="sell",
        qty=qty,
        exec_price=exec_price,
        commission=commission,
        stamp_tax=stamp_tax,
        slippage_cost=slippage_cost,
        total_cost=total_cost,
        cash_before=cash_before,
        cash_after=cash,
        shares_before=shares_before,
        shares_after=shares,
        exec_price_type=price_type,
    )
    ctx.append_order_event(
        idx=idx,
        side="sell",
        qty=requested_qty,
        filled_qty=qty,
        price=exec_price,
        status="filled",
        reason="partial_fill" if qty < requested_qty else "",
        cash_before=cash_before,
        cash_after=cash,
        shares_before=shares_before,
        shares_after=shares,
        exec_price_type=price_type,
    )
    pending_sell = shares > 0
    pending_sell_price_type = "open" if pending_sell else ctx.default_sell_price_type
    if shares <= 0:
        active_stock_code = None
        if cycle_buy_cash > FLOAT_TOLERANCE:
            if ctx.collect_arrays:
                assert ctx.trade_return_arr is not None
                ctx.trade_return_arr[idx] = cycle_sell_cash / cycle_buy_cash - 1.0
            cycle_buy_cash = 0.0
            cycle_sell_cash = 0.0
    return (
        cash,
        shares,
        pending_sell,
        pending_sell_price_type,
        active_stock_code,
        cycle_buy_cash,
        cycle_sell_cash,
    )


def _force_window_close(
    ctx: _CashExecutionContext,
    *,
    cash: float,
    shares: int,
    cycle_buy_cash: float,
    cycle_sell_cash: float,
) -> tuple[float, int]:
    idx = len(ctx.close_arr) - 1
    raw_price = ctx.close_arr[idx]
    exec_price = apply_slippage(raw_price, "sell", ctx.tc.slippage_bps if ctx.cost_enabled else 0.0)
    qty = shares
    cash_before = cash
    shares_before = shares
    notional, slippage_cost, commission, stamp_tax, total_cost = _calc_order_costs(
        qty=qty,
        exec_price=exec_price,
        raw_price=raw_price,
        side="sell",
        cfg=ctx.cfg,
        cost_enabled=ctx.cost_enabled,
    )
    cash += notional - total_cost
    cycle_sell_cash += notional - total_cost
    shares = 0
    ctx.append_fill_event(
        idx=idx,
        side="sell",
        qty=qty,
        exec_price=exec_price,
        commission=commission,
        stamp_tax=stamp_tax,
        slippage_cost=slippage_cost,
        total_cost=total_cost,
        cash_before=cash_before,
        cash_after=cash,
        shares_before=shares_before,
        shares_after=0,
        exec_price_type="close",
        note="forced_window_close",
    )
    ctx.append_order_event(
        idx=idx,
        side="sell",
        qty=qty,
        filled_qty=qty,
        price=exec_price,
        status="filled",
        reason="forced_window_close",
        cash_before=cash_before,
        cash_after=cash,
        shares_before=shares_before,
        shares_after=0,
        exec_price_type="close",
        note="forced_window_close",
    )
    if ctx.collect_arrays:
        assert ctx.sell_price is not None
        assert ctx.commission_arr is not None
        assert ctx.stamp_arr is not None
        assert ctx.slippage_arr is not None
        assert ctx.total_cost_arr is not None
        assert ctx.trade_return_arr is not None
        ctx.sell_price[idx] = exec_price
        ctx.commission_arr[idx] += commission
        ctx.stamp_arr[idx] += stamp_tax
        ctx.slippage_arr[idx] += slippage_cost
        ctx.total_cost_arr[idx] += total_cost
        if cycle_buy_cash > FLOAT_TOLERANCE:
            ctx.trade_return_arr[idx] = cycle_sell_cash / cycle_buy_cash - 1.0
    return cash, shares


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
) -> _CashExecutionContext:
    prev_close_arr = np.empty(len(close_arr), dtype="float64")
    if len(close_arr) > 0:
        prev_close_arr[0] = 0.0
    if len(close_arr) > 1:
        prev_close_arr[1:] = close_arr[:-1]
    return _CashExecutionContext(
        open_arr=open_arr,
        high_arr=high_arr,
        low_arr=low_arr,
        close_arr=close_arr,
        vol_arr=vol_arr,
        prev_close_arr=prev_close_arr,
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
            getattr(cfg.portfolio, "max_gross_exposure", 1.0),
            name="portfolio.max_gross_exposure",
        ),
        single_position_cap_ratio=(
            None if max_single_position_ratio is None else float(max_single_position_ratio)
        ),
        cons=cons,
        cfg=cfg,
        tc=tc,
        cost_enabled=cost_enabled,
        fill_events=fill_events,
        order_events=order_events,
    )


def _simulate_cash_execution(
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
    quote_resolver: Callable[[str, str], dict[str, object] | None] | None = None,
    collect_arrays: bool = True,
) -> dict[str, Any]:
    n = len(open_arr)
    cash = float(initial_capital)
    shares = 0
    pending_sell = False
    normalized_sell_timing = str(sell_timing).strip().lower()
    pending_sell_price_type = "open" if normalized_sell_timing == "next_open" else "close"
    active_stock_code: str | None = None
    cycle_buy_cash = 0.0
    cycle_sell_cash = 0.0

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
    suppressed_signal_indices: list[int] = []
    last_sell_attempt_date: str | None = None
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
    )

    for idx in range(n):
        stock_code = _resolve_text(stock_code_arr, idx) or None
        stock_name = _resolve_text(stock_name_arr, idx) or None
        trade_date = _resolve_text(trade_date_arr, idx)
        displaced_row = False
        held_quote_tradable = True
        scheduled_quote: tuple[object, ...] | None = None
        if shares <= 0 and pending_sell:
            pending_sell = False
            pending_sell_price_type = ctx.default_sell_price_type
        if shares <= 0:
            active_stock_code = None
        elif stock_code_arr is not None:
            if not stock_code:
                stock_code = None
            if active_stock_code and stock_code != active_stock_code:
                if not pending_sell or quote_resolver is None:
                    row_label = stock_code if stock_code else None
                    raise DataValidationError(
                        "slot cash executor detected stock_code switch while a sell is pending or shares remain: "
                        f"held={active_stock_code!r}, row={row_label!r}, trade_date={trade_date!r}. "
                        "A held-quote resolver is required to preserve slot ownership."
                    )
                held_quote = quote_resolver(active_stock_code, trade_date)
                if held_quote is None:
                    raise DataValidationError(
                        "slot cash executor cannot resolve held stock quote: "
                        f"held={active_stock_code!r}, trade_date={trade_date!r}."
                    )
                scheduled_quote = (
                    ctx.open_arr[idx],
                    ctx.high_arr[idx],
                    ctx.low_arr[idx],
                    ctx.close_arr[idx],
                    ctx.vol_arr[idx] if ctx.vol_arr is not None else None,
                    ctx.prev_close_arr[idx],
                    ctx.stock_code_arr[idx] if ctx.stock_code_arr is not None else None,
                    ctx.stock_name_arr[idx] if ctx.stock_name_arr is not None else None,
                )
                ctx.open_arr[idx] = float(held_quote["open"])
                ctx.high_arr[idx] = float(held_quote["high"])
                ctx.low_arr[idx] = float(held_quote["low"])
                ctx.close_arr[idx] = float(held_quote["close"])
                ctx.prev_close_arr[idx] = float(held_quote["previous_close"])
                if ctx.vol_arr is not None:
                    ctx.vol_arr[idx] = float(held_quote["volume"])
                if ctx.stock_code_arr is not None:
                    ctx.stock_code_arr[idx] = active_stock_code
                if ctx.stock_name_arr is not None:
                    ctx.stock_name_arr[idx] = str(held_quote.get("stock_name") or "")
                stock_code = active_stock_code
                stock_name = str(held_quote.get("stock_name") or "") or None
                held_quote_tradable = bool(held_quote.get("tradable", True))
                displaced_row = True
            if active_stock_code is None:
                active_stock_code = stock_code

        previous_position = shares > 0
        entry_requested = bool(entry[idx]) and not displaced_row
        exit_requested = bool(exit_[idx]) or pending_sell
        if pending_sell and trade_date and last_sell_attempt_date == trade_date:
            exit_requested = False
        buy_exec = False
        sell_exec = False
        pending_sell_on_buy = False
        if not previous_position and entry_requested:
            buy_exec = True
            if exit_requested and not allow_intraday:
                if normalized_sell_timing == "signal_close":
                    sell_exec = True
                else:
                    pending_sell_on_buy = True
            else:
                sell_exec = exit_requested
        elif previous_position and exit_requested:
            sell_exec = True

        if buy_exec:
            cash, shares, cycle_buy_cash, cycle_sell_cash, active_stock_code, buy_filled = _execute_buy(
                ctx,
                idx=idx,
                stock_code=stock_code,
                stock_name=stock_name,
                cash=cash,
                shares=shares,
                cycle_buy_cash=cycle_buy_cash,
                cycle_sell_cash=cycle_sell_cash,
                active_stock_code=active_stock_code,
            )
            if buy_filled and pending_sell_on_buy:
                pending_sell = True
                pending_sell_price_type = "open"
        if sell_exec and shares > 0:
            last_sell_attempt_date = trade_date or last_sell_attempt_date
            if displaced_row and not held_quote_tradable:
                price_type = pending_sell_price_type if pending_sell else ctx.default_sell_price_type
                raw_price = ctx.open_arr[idx] if price_type == "open" else ctx.close_arr[idx]
                _skip_order(
                    ctx,
                    idx=idx,
                    side="sell",
                    qty=shares,
                    price=raw_price,
                    reason="missing_quote",
                    cash=cash,
                    shares=shares,
                    price_type=price_type,
                )
                pending_sell = True
                pending_sell_price_type = "open"
            else:
                (
                    cash,
                    shares,
                    pending_sell,
                    pending_sell_price_type,
                    active_stock_code,
                    cycle_buy_cash,
                    cycle_sell_cash,
                ) = _execute_sell(
                    ctx,
                    idx=idx,
                    stock_code=stock_code,
                    stock_name=stock_name,
                    cash=cash,
                    shares=shares,
                    pending_sell=pending_sell,
                    pending_sell_price_type=pending_sell_price_type,
                    active_stock_code=active_stock_code,
                    cycle_buy_cash=cycle_buy_cash,
                    cycle_sell_cash=cycle_sell_cash,
                )
        if displaced_row:
            if shares > 0:
                suppressed_signal_indices.append(idx)
                if ctx.buy_timing == "next_open" and idx + 1 < n:
                    entry[idx + 1] = False
            elif scheduled_quote is not None:
                (
                    ctx.open_arr[idx],
                    ctx.high_arr[idx],
                    ctx.low_arr[idx],
                    ctx.close_arr[idx],
                    scheduled_volume,
                    ctx.prev_close_arr[idx],
                    scheduled_stock_code,
                    scheduled_stock_name,
                ) = scheduled_quote
                if ctx.vol_arr is not None and scheduled_volume is not None:
                    ctx.vol_arr[idx] = scheduled_volume
                if ctx.stock_code_arr is not None:
                    ctx.stock_code_arr[idx] = scheduled_stock_code
                if ctx.stock_name_arr is not None:
                    ctx.stock_name_arr[idx] = scheduled_stock_name
        if collect_arrays:
            assert shares_arr is not None
            assert cash_arr is not None
            shares_arr[idx] = shares
            cash_arr[idx] = cash

    if n > 0 and normalized_sell_timing == "next_open" and shares > 0:
        cash, shares = _force_window_close(
            ctx,
            cash=cash,
            shares=shares,
            cycle_buy_cash=cycle_buy_cash,
            cycle_sell_cash=cycle_sell_cash,
        )
        if collect_arrays:
            assert shares_arr is not None
            assert cash_arr is not None
            shares_arr[-1] = 0
            cash_arr[-1] = cash
    elif collect_arrays and n > 0 and shares > 0 and cycle_buy_cash > FLOAT_TOLERANCE:
        assert trade_return_arr is not None
        marked_value = cycle_sell_cash + shares * close_arr[-1]
        trade_return_arr[-1] = marked_value / cycle_buy_cash - 1.0

    if collect_arrays:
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
            "suppressed_signal_indices": suppressed_signal_indices,
        }
    final_equity = cash + (shares * close_arr[-1] if n > 0 else 0.0)
    return {"final_equity": final_equity}


__all__ = ["_simulate_cash_execution"]
