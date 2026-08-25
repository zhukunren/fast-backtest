"""Performance-sensitive cash execution for slot-like net-value engines."""

from __future__ import annotations

from typing import Any

import numpy as np

from core.constants import FLOAT_TOLERANCE
from ..constraints import max_trade_qty
from .cost_helpers import _calc_order_costs, _max_affordable_buy_qty, _require_portfolio_fraction
from .cash_execution_primitives import (
    CashExecutionContext as _CashExecutionContext,
    buy_budget as _buy_budget,
    buy_qty as _buy_qty,
    execution_price as _execution_price,
    last_valid_mark_price,  # noqa: F401
    resolve_text as _resolve_text,  # noqa: F401
    skip_order as _skip_order,
    untradable_reason as _is_untradable,
)
from .quote_utils import (  # noqa: F401
    build_last_valid_mark_prices,
    is_valid_quote_price,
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
    exec_price = _execution_price(
        raw_price,
        side="buy",
        slippage_bps=ctx.tc.slippage_bps if ctx.cost_enabled else 0.0,
    )
    if exec_price is None:
        _skip_order(
            ctx,
            idx=idx,
            side="buy",
            qty=0,
            price=raw_price,
            reason="invalid_price",
            cash=cash,
            shares=shares,
            price_type=price_type,
        )
        return cash, shares, cycle_buy_cash, cycle_sell_cash, active_stock_code, False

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
    exec_price = _execution_price(
        raw_price,
        side="sell",
        slippage_bps=ctx.tc.slippage_bps if ctx.cost_enabled else 0.0,
    )
    if exec_price is None:
        _skip_order(
            ctx,
            idx=idx,
            side="sell",
            qty=shares,
            price=raw_price,
            reason="invalid_price",
            cash=cash,
            shares=shares,
            price_type=price_type,
        )
        return cash, shares, True, "open", active_stock_code, cycle_buy_cash, cycle_sell_cash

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
    exec_price = _execution_price(
        raw_price,
        side="sell",
        slippage_bps=ctx.tc.slippage_bps if ctx.cost_enabled else 0.0,
    )
    if exec_price is None:
        _skip_order(
            ctx,
            idx=idx,
            side="sell",
            qty=shares,
            price=raw_price,
            reason="invalid_price",
            cash=cash,
            shares=shares,
            price_type="close",
        )
        return cash, shares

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
    pre_close_arr: np.ndarray | None = None,
) -> _CashExecutionContext:
    prev_close_arr = np.empty(len(close_arr), dtype="float64")
    if len(close_arr) > 0:
        prev_close_arr[0] = np.nan
    if len(close_arr) > 1:
        prev_close_arr[1:] = close_arr[:-1]
    if pre_close_arr is not None:
        supplied = np.asarray(pre_close_arr, dtype="float64")
        if len(supplied) != len(close_arr):
            raise ValueError("pre_close_arr and close_arr must have the same length")
        valid_supplied = np.isfinite(supplied) & (supplied > FLOAT_TOLERANCE)
        prev_close_arr[valid_supplied] = supplied[valid_supplied]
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
        single_position_cap_ratio=(None if max_single_position_ratio is None else float(max_single_position_ratio)),
        cons=cons,
        cfg=cfg,
        tc=tc,
        cost_enabled=cost_enabled,
        fill_events=fill_events,
        order_events=order_events,
    )
