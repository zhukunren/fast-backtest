"""
Position/return calculation helpers.
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

from core.constants import (
    COL_TRADE_DATE,
    DEFAULT_LOT_SIZE,
    DIRECTION_BUY,
    DIRECTION_SELL,
    FLOAT_TOLERANCE,
    SIGNAL_COL_DIRECTION,
)
from core.exceptions import ConfigurationError
from core.logging_utils import log_warn
from core.returns_calculator import compute_positions_and_returns
from core.normalizers import normalize_direction_series

from ..constraints import is_limit_locked, is_no_trade_day, max_trade_qty
from ..costs import apply_slippage, cost_from_config, get_tc, is_cost_enabled

try:
    from numba import njit

    _NUMBA_AVAILABLE = True
except Exception:
    njit = None
    _NUMBA_AVAILABLE = False

_NET_VALUE_JIT_WARNED = False


def reset_net_value_jit_warning() -> None:
    """重置 JIT 告警标记（用于多次运行的全局状态隔离）。"""
    global _NET_VALUE_JIT_WARNED
    _NET_VALUE_JIT_WARNED = False


def _stable_net_value(daily_returns: pd.Series | np.ndarray) -> np.ndarray:
    growth = np.asarray(1.0 + np.asarray(daily_returns, dtype="float64"), dtype=np.longdouble)
    return np.cumprod(growth, dtype=np.longdouble).astype("float64")


def _build_entry_exit_from_direction(
    direction: pd.Series,
    *,
    buy_timing: str,
    sell_timing: str,
    allow_intraday: bool,
) -> tuple[np.ndarray, np.ndarray, bool]:
    buy_timing = str(buy_timing).strip().lower() or "next_open"
    if buy_timing == "signal_close":
        entry = direction.eq(DIRECTION_BUY).fillna(False).to_numpy(dtype=bool)
    else:
        entry = direction.shift(1).eq(DIRECTION_BUY).fillna(False).to_numpy(dtype=bool)
    if str(sell_timing).lower() == "next_open":
        exit_ = direction.shift(1).eq(DIRECTION_SELL).fillna(False).to_numpy(dtype=bool)
        allow_intraday = False
    else:
        exit_ = direction.eq(DIRECTION_SELL).fillna(False).to_numpy(dtype=bool)
    return entry, exit_, allow_intraday


def _normalize_buy_timing(execution_policy) -> str:
    buy_timing = str(getattr(execution_policy, "buy_timing", "")).strip().lower() if execution_policy is not None else ""
    return buy_timing or "next_open"


def _buy_exec_price_series(
    df: pd.DataFrame,
    *,
    buy_exec: pd.Series | np.ndarray,
    buy_timing: str,
) -> pd.Series:
    price_col = "close" if str(buy_timing).strip().lower() == "signal_close" else "open"
    buy_exec_ser = pd.Series(buy_exec, index=df.index, dtype=bool)
    return df[price_col].where(buy_exec_ser, np.nan)


def _trade_cost_rates_from_config(cfg) -> tuple[float, float]:
    tc = get_tc(cfg)
    if not is_cost_enabled(cfg):
        return 0.0, 0.0

    buy_rate = 0.0
    sell_rate = 0.0
    if bool(getattr(tc, "include_buy_commission", True)):
        buy_rate += float(getattr(tc, "commission_rate", 0.0))
    if bool(getattr(tc, "include_sell_commission", True)):
        sell_rate += float(getattr(tc, "commission_rate", 0.0))
    sell_rate += float(getattr(tc, "stamp_duty_rate", 0.0))
    slippage_rate = float(getattr(tc, "slippage_bps", 0.0)) / 10000.0
    if slippage_rate > 0:
        buy_rate += slippage_rate
        sell_rate += slippage_rate
    return buy_rate, sell_rate


def _apply_trade_return_cost_approx(
    trade_return: pd.Series,
    *,
    buy_exec: pd.Series,
    sell_exec: pd.Series,
    cfg,
) -> pd.Series:
    buy_rate, sell_rate = _trade_cost_rates_from_config(cfg)
    if buy_rate <= FLOAT_TOLERANCE and sell_rate <= FLOAT_TOLERANCE:
        return trade_return

    gross = pd.to_numeric(trade_return, errors="coerce")
    out = pd.Series(np.nan, index=gross.index, dtype="float64")
    entry_factor = pd.Series(np.nan, index=gross.index, dtype="float64")
    entry_factor.loc[buy_exec.astype(bool)] = 1.0 - buy_rate
    entry_factor = entry_factor.ffill().fillna(1.0)

    mask = sell_exec.astype(bool)
    out.loc[mask] = (1.0 + gross.loc[mask].fillna(0.0)) * entry_factor.loc[mask] * (1.0 - sell_rate) - 1.0
    return out


def _calc_order_costs(
    *,
    qty: int,
    exec_price: float,
    raw_price: float,
    side: str,
    cfg,
    cost_enabled: bool,
) -> tuple[float, float, float, float, float]:
    if qty <= 0:
        return 0.0, 0.0, 0.0, 0.0, 0.0

    notional = qty * exec_price
    if side == "buy":
        slippage_cost = max(exec_price - raw_price, 0.0) * qty
    else:
        slippage_cost = max(raw_price - exec_price, 0.0) * qty

    commission = 0.0
    stamp_tax = 0.0
    total_cost = 0.0
    if cost_enabled:
        breakdown = cost_from_config(cfg, side=side, notional=notional, slippage_cost=0.0)
        commission = breakdown.commission
        stamp_tax = breakdown.stamp_tax
        total_cost = breakdown.total
    return notional, slippage_cost, commission, stamp_tax, total_cost


def _max_affordable_buy_qty(
    *,
    cash: float,
    qty_limit: int,
    lot_size: int,
    exec_price: float,
    open_price: float,
    cfg,
    cost_enabled: bool,
) -> tuple[int, float, float, float, float, float]:
    qty_limit = (int(qty_limit) // lot_size) * lot_size
    if cash <= FLOAT_TOLERANCE or qty_limit <= 0 or exec_price <= FLOAT_TOLERANCE:
        return 0, 0.0, 0.0, 0.0, 0.0, 0.0

    best_qty = 0
    best_tuple = (0.0, 0.0, 0.0, 0.0, 0.0)
    left = 1
    right = qty_limit // lot_size
    while left <= right:
        mid = (left + right) // 2
        qty = mid * lot_size
        order_tuple = _calc_order_costs(
            qty=qty,
            exec_price=exec_price,
            raw_price=open_price,
            side="buy",
            cfg=cfg,
            cost_enabled=cost_enabled,
        )
        needed = order_tuple[0] + order_tuple[4]
        if needed <= cash + FLOAT_TOLERANCE:
            best_qty = qty
            best_tuple = order_tuple
            left = mid + 1
        else:
            right = mid - 1

    return (best_qty, *best_tuple)


def _simulate_cash_execution(
    *,
    open_arr: np.ndarray,
    high_arr: np.ndarray,
    low_arr: np.ndarray,
    close_arr: np.ndarray,
    vol_arr: np.ndarray | None,
    entry: np.ndarray,
    exit_: np.ndarray,
    initial_capital: float,
    allow_intraday: bool,
    buy_timing: str,
    sell_timing: str,
    lot_size: int,
    cash_buffer_pct: float,
    allow_partial_fill: bool,
    cons,
    cfg,
    tc,
    stock_code_val: str | None,
    stock_name_val: str | None,
    cost_enabled: bool,
    collect_arrays: bool = True,
) -> dict:
    n = len(open_arr)
    cash = float(initial_capital)
    shares = 0
    pending_sell = False

    shares_arr = np.zeros(n, dtype=int) if collect_arrays else None
    cash_arr = np.zeros(n, dtype="float64") if collect_arrays else None
    buy_price = np.full(n, np.nan) if collect_arrays else None
    sell_price = np.full(n, np.nan) if collect_arrays else None
    commission_arr = np.zeros(n, dtype="float64") if collect_arrays else None
    stamp_arr = np.zeros(n, dtype="float64") if collect_arrays else None
    slippage_arr = np.zeros(n, dtype="float64") if collect_arrays else None
    total_cost_arr = np.zeros(n, dtype="float64") if collect_arrays else None
    trade_return_arr = np.full(n, np.nan, dtype="float64") if collect_arrays else None

    prev_close_np = np.empty(n, dtype="float64")
    if n > 0:
        prev_close_np[0] = 0.0
    if n > 1:
        prev_close_np[1:] = close_arr[:-1]

    buy_timing = str(buy_timing).strip().lower() or "next_open"
    cycle_buy_cash = 0.0
    cycle_sell_cash = 0.0

    for i in range(n):
        if shares <= 0 and pending_sell:
            pending_sell = False

        prev_pos = 1 if shares > 0 else 0
        e = entry[i]
        x = exit_[i] or pending_sell

        buy_exec = False
        sell_exec = False
        pending_sell_on_buy = False
        if prev_pos == 0 and e:
            if x and (not allow_intraday):
                buy_exec = True
                if str(sell_timing).lower() == "signal_close":
                    sell_exec = True
                else:
                    pending_sell_on_buy = True
            else:
                buy_exec = True
                sell_exec = bool(x)
        elif prev_pos == 1 and x:
            sell_exec = True

        buy_filled = False
        if buy_exec:
            open_price = open_arr[i]
            high_price = high_arr[i]
            low_price = low_arr[i]
            close_price = close_arr[i]
            volume = vol_arr[i] if vol_arr is not None else None
            _pc = prev_close_np[i]
            prev_close = None if (np.isnan(_pc) if isinstance(_pc, float) else False) else _pc
            if cons.enable_no_trade_day and is_no_trade_day(
                open_price=open_price,
                high_price=high_price,
                low_price=low_price,
                close_price=close_price,
                volume=volume,
            ):
                buy_exec = False
            elif cons.enable_limit and is_limit_locked(
                open_price=open_price,
                high_price=high_price,
                low_price=low_price,
                close_price=close_price,
                prev_close=prev_close,
                limit_up_pct=cons.limit_up_pct,
                limit_down_pct=cons.limit_down_pct,
                side="buy",
                stock_code=stock_code_val,
                stock_name=stock_name_val,
            ):
                buy_exec = False

        if buy_exec:
            open_price = open_arr[i]
            exec_price = apply_slippage(open_price, "buy", tc.slippage_bps if cost_enabled else 0.0)
            if buy_timing == "signal_close":
                open_price = close_arr[i]
                exec_price = apply_slippage(open_price, "buy", tc.slippage_bps if cost_enabled else 0.0)
            close_i = close_arr[i]
            equity_est = cash + shares * close_i
            max_gross = float(getattr(cfg.portfolio, "max_gross_exposure", 1.0) or 1.0)
            target_total = equity_est * max_gross
            invested = shares * close_i
            remaining_target = max(target_total - invested, 0.0)
            budget = min(cash * (1 - cash_buffer_pct), remaining_target)
            if budget > 0 and exec_price > 0:
                qty = int(budget // exec_price)
                qty = (qty // lot_size) * lot_size
            else:
                qty = 0
            if cons.enable_volume_limit and vol_arr is not None:
                max_qty = max_trade_qty(
                    volume=vol_arr[i],
                    participation_rate=float(cons.max_participation_rate),
                    lot_size=lot_size,
                )
                if max_qty > 0:
                    qty = min(qty, max_qty)

            if qty > 0:
                notional, slippage_cost, commission, stamp_tax, total_cost = _calc_order_costs(
                    qty=qty,
                    exec_price=exec_price,
                    raw_price=open_price,
                    side="buy",
                    cfg=cfg,
                    cost_enabled=cost_enabled,
                )
                needed = notional + total_cost

                if needed > cash and allow_partial_fill:
                    qty, notional, slippage_cost, commission, stamp_tax, total_cost = _max_affordable_buy_qty(
                        cash=cash,
                        qty_limit=qty,
                        lot_size=lot_size,
                        exec_price=exec_price,
                        open_price=open_price,
                        cfg=cfg,
                        cost_enabled=cost_enabled,
                    )
                    needed = notional + total_cost if qty > 0 else 0.0
                if needed > 0 and needed <= cash and qty > 0:
                    if shares <= 0:
                        cycle_buy_cash = 0.0
                        cycle_sell_cash = 0.0
                    cash -= needed
                    shares += qty
                    cycle_buy_cash += needed
                    if collect_arrays:
                        buy_price[i] = exec_price
                        commission_arr[i] = commission
                        stamp_arr[i] = stamp_tax
                        slippage_arr[i] = slippage_cost
                        total_cost_arr[i] = total_cost
                    buy_filled = True

        if buy_filled and pending_sell_on_buy:
            pending_sell = True

        if sell_exec and shares > 0:
            open_price = open_arr[i]
            high_price = high_arr[i]
            low_price = low_arr[i]
            close_price = close_arr[i]
            volume = vol_arr[i] if vol_arr is not None else None
            _pc = prev_close_np[i]
            prev_close = None if (np.isnan(_pc) if isinstance(_pc, float) else False) else _pc
            if cons.enable_no_trade_day and is_no_trade_day(
                open_price=open_price,
                high_price=high_price,
                low_price=low_price,
                close_price=close_price,
                volume=volume,
            ):
                sell_exec = False
                pending_sell = True
            elif cons.enable_limit and is_limit_locked(
                open_price=open_price,
                high_price=high_price,
                low_price=low_price,
                close_price=close_price,
                prev_close=prev_close,
                limit_up_pct=cons.limit_up_pct,
                limit_down_pct=cons.limit_down_pct,
                side="sell",
                stock_code=stock_code_val,
                stock_name=stock_name_val,
            ):
                sell_exec = False
                pending_sell = True

        if sell_exec and shares > 0:
            exit_price_raw = open_arr[i] if str(sell_timing).lower() == "next_open" else close_arr[i]
            exec_price = apply_slippage(exit_price_raw, "sell", tc.slippage_bps if cost_enabled else 0.0)
            qty_to_sell = shares
            if cons.enable_volume_limit and vol_arr is not None:
                max_qty = max_trade_qty(
                    volume=vol_arr[i],
                    participation_rate=float(cons.max_participation_rate),
                    lot_size=lot_size,
                )
                if max_qty > 0:
                    qty_to_sell = min(qty_to_sell, max_qty)
                else:
                    qty_to_sell = 0
            if qty_to_sell <= 0:
                pending_sell = True
                sell_exec = False
            if sell_exec and qty_to_sell > 0:
                notional, slippage_cost, commission, stamp_tax, total_cost = _calc_order_costs(
                    qty=qty_to_sell,
                    exec_price=exec_price,
                    raw_price=exit_price_raw,
                    side="sell",
                    cfg=cfg,
                    cost_enabled=cost_enabled,
                )
                cash += notional - total_cost
                cycle_sell_cash += notional - total_cost
                if collect_arrays:
                    sell_price[i] = exec_price
                    commission_arr[i] = commission_arr[i] + commission
                    stamp_arr[i] = stamp_arr[i] + stamp_tax
                    slippage_arr[i] = slippage_arr[i] + slippage_cost
                    total_cost_arr[i] = total_cost_arr[i] + total_cost
                shares -= qty_to_sell
                pending_sell = shares > 0
                if shares <= 0 and cycle_buy_cash > FLOAT_TOLERANCE:
                    if collect_arrays:
                        trade_return_arr[i] = cycle_sell_cash / cycle_buy_cash - 1.0
                    cycle_buy_cash = 0.0
                    cycle_sell_cash = 0.0

        if collect_arrays:
            shares_arr[i] = shares
            cash_arr[i] = cash

    if n > 0 and str(sell_timing).lower() == "next_open" and shares > 0:
        exit_price_raw = close_arr[-1]
        exec_price = apply_slippage(exit_price_raw, "sell", tc.slippage_bps if cost_enabled else 0.0)
        qty_to_sell = shares
        notional, slippage_cost, commission, stamp_tax, total_cost = _calc_order_costs(
            qty=qty_to_sell,
            exec_price=exec_price,
            raw_price=exit_price_raw,
            side="sell",
            cfg=cfg,
            cost_enabled=cost_enabled,
        )
        cash += notional - total_cost
        cycle_sell_cash += notional - total_cost
        shares = 0
        if collect_arrays:
            sell_price[-1] = exec_price
            commission_arr[-1] = commission_arr[-1] + commission
            stamp_arr[-1] = stamp_arr[-1] + stamp_tax
            slippage_arr[-1] = slippage_arr[-1] + slippage_cost
            total_cost_arr[-1] = total_cost_arr[-1] + total_cost
            if cycle_buy_cash > FLOAT_TOLERANCE:
                trade_return_arr[-1] = cycle_sell_cash / cycle_buy_cash - 1.0
            shares_arr[-1] = 0
            cash_arr[-1] = cash
    elif collect_arrays and n > 0 and shares > 0 and cycle_buy_cash > FLOAT_TOLERANCE:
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
        }

    final_equity = cash + (shares * close_arr[-1] if n > 0 else 0.0)
    return {"final_equity": final_equity}


def _apply_cash_accounting(
    *,
    shares_arr: np.ndarray,
    cash_arr: np.ndarray,
    close_arr: np.ndarray,
    initial_capital: float,
) -> dict:
    position_value_arr = shares_arr * close_arr
    equity_arr = cash_arr + position_value_arr
    daily_return = np.zeros(len(equity_arr), dtype="float64")
    if len(equity_arr) > 1:
        prev = equity_arr[:-1]
        curr = equity_arr[1:]
        valid = prev != 0
        daily_return[1:][valid] = curr[valid] / prev[valid] - 1.0
    init_cap = float(initial_capital) if float(initial_capital) > 0 else np.nan
    net_value = equity_arr / init_cap
    utilization_rate = np.where(equity_arr != 0, position_value_arr / equity_arr, 0.0)
    position = (shares_arr > 0).astype(int)
    return {
        "position_value_abs": position_value_arr,
        "equity": equity_arr,
        "daily_return": daily_return,
        "net_value": net_value,
        "utilization_rate": utilization_rate,
        "position": position,
    }


def add_position_and_returns(
    df: pd.DataFrame,
    *,
    execution_policy=None,
    apply_costs: bool = True,
    cfg=None,
) -> pd.DataFrame:
    """
    计算日收益率，买入信号第二天开盘买，卖出信号第二天开盘卖。
    """
    df = df.copy()
    if COL_TRADE_DATE in df.columns:
        if not pd.api.types.is_datetime64_any_dtype(df[COL_TRADE_DATE]):
            df[COL_TRADE_DATE] = pd.to_datetime(df[COL_TRADE_DATE], errors="raise").dt.normalize()
        if not df[COL_TRADE_DATE].is_monotonic_increasing:
            df = df.sort_values(COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)
        elif not isinstance(df.index, pd.RangeIndex):
            df = df.reset_index(drop=True)
    else:
        df = df.reset_index(drop=True)
    # Pre-compute normalized directions as array to avoid per-row normalize_direction()
    direction = normalize_direction_series(df[SIGNAL_COL_DIRECTION])
    df[SIGNAL_COL_DIRECTION] = direction
    buy_timing = _normalize_buy_timing(execution_policy)
    entry, exit_, allow_intraday = _build_entry_exit_from_direction(
        direction,
        buy_timing=buy_timing,
        sell_timing="next_open",
        allow_intraday=False,
    )

    open_arr = df["open"].to_numpy(dtype="float64", copy=False)
    close_arr = df["close"].to_numpy(dtype="float64", copy=False)
    positions, buy_exec, sell_exec, daily_returns = compute_positions_and_returns(
        open_arr,
        close_arr,
        entry,
        exit_,
        allow_intraday=allow_intraday,
        buy_timing=buy_timing,
        sell_timing="next_open",
    )

    df["position"] = pd.Series(positions, index=df.index, dtype=int)
    df["buy_price"] = _buy_exec_price_series(df, buy_exec=buy_exec, buy_timing=buy_timing)
    df["sell_price"] = df["open"].where(sell_exec, np.nan)
    df["daily_return"] = pd.Series(daily_returns, index=df.index, dtype="float64")
    df["net_value"] = _stable_net_value(df["daily_return"])
    df = _force_final_exit_next_open(df)
    buy_exec_ser, sell_exec_ser = _infer_exec_flags_next_open(df)
    df["trade_return"] = _build_trade_return(
        df["buy_price"],
        df["sell_price"],
        sell_exec=sell_exec_ser,
    )

    if apply_costs:
        if cfg is None:
            raise ConfigurationError("add_position_and_returns 需要显式传入 cfg（当 apply_costs=True）。")
        df = _apply_costs_rate(
            df,
            buy_exec=buy_exec_ser,
            sell_exec=sell_exec_ser,
            cfg=cfg,
        )
        df["trade_return"] = _apply_trade_return_cost_approx(
            df["trade_return"],
            buy_exec=buy_exec_ser,
            sell_exec=sell_exec_ser,
            cfg=cfg,
        )

    return df


def _apply_costs_rate(
    df: pd.DataFrame,
    *,
    buy_exec: pd.Series,
    sell_exec: pd.Series,
    cfg=None,
) -> pd.DataFrame:
    if cfg is None:
        raise ConfigurationError("_apply_costs_rate 需要显式传入 cfg。")
    tc = get_tc(cfg)
    if not is_cost_enabled(cfg):
        return df

    buy_rate = 0.0
    sell_rate = 0.0
    if bool(getattr(tc, "include_buy_commission", True)):
        buy_rate += float(getattr(tc, "commission_rate", 0.0))
    if bool(getattr(tc, "include_sell_commission", True)):
        sell_rate += float(getattr(tc, "commission_rate", 0.0))
    sell_rate += float(getattr(tc, "stamp_duty_rate", 0.0))
    slippage_rate = float(getattr(tc, "slippage_bps", 0.0)) / 10000.0
    if slippage_rate > 0:
        buy_rate += slippage_rate
        sell_rate += slippage_rate

    df["cost_rate"] = 0.0
    if buy_rate:
        df.loc[buy_exec, "cost_rate"] = df.loc[buy_exec, "cost_rate"] + buy_rate
    if sell_rate:
        df.loc[sell_exec, "cost_rate"] = df.loc[sell_exec, "cost_rate"] + sell_rate
    df["daily_return"] = (1 + df["daily_return"]) * (1 - df["cost_rate"]) - 1
    df["net_value"] = _stable_net_value(df["daily_return"])
    return df


def _safe_last_value(series: pd.Series) -> float:
    if series is None or len(series) == 0:
        return np.nan
    try:
        return float(series.iloc[-1])
    except Exception:
        return np.nan


def _force_final_exit_next_open(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty or "position" not in df.columns or "sell_price" not in df.columns:
        return df
    if int(pd.to_numeric(df["position"], errors="coerce").fillna(0).iloc[-1]) != 1:
        return df
    sell_price = pd.to_numeric(df["sell_price"], errors="coerce")
    if pd.notna(sell_price.iloc[-1]):
        return df
    close_price = pd.to_numeric(df["close"], errors="coerce").iloc[-1]
    last_idx = df.index[-1]
    df.loc[last_idx, "position"] = 0
    df.loc[last_idx, "sell_price"] = close_price
    return df


def _build_cost_summary(
    df: pd.DataFrame,
    *,
    buy_exec: pd.Series,
    sell_exec: pd.Series,
    pre_net_value: float,
    post_net_value: float,
) -> dict:
    buy_cnt = int(pd.to_numeric(buy_exec, errors="coerce").fillna(0).astype(int).sum())
    sell_cnt = int(pd.to_numeric(sell_exec, errors="coerce").fillna(0).astype(int).sum())
    cost_drag = np.nan
    if np.isfinite(pre_net_value) and pre_net_value:
        if np.isfinite(post_net_value):
            cost_drag = 1.0 - (post_net_value / pre_net_value)
    if "cost_rate" in df.columns:
        cost_rate_sum = float(pd.to_numeric(df["cost_rate"], errors="coerce").fillna(0.0).sum())
    else:
        cost_rate_sum = 0.0
    return {
        "buy_cnt": buy_cnt,
        "sell_cnt": sell_cnt,
        "net_value_pre_cost": pre_net_value,
        "net_value_post_cost": post_net_value,
        "cost_drag": cost_drag,
        "cost_rate_sum": cost_rate_sum,
    }


def _build_trade_return(
    buy_price: pd.Series,
    sell_price: pd.Series,
    *,
    sell_exec: pd.Series,
) -> pd.Series:
    entry_price_ffill = buy_price.ffill()
    trade_return = pd.Series(np.nan, index=buy_price.index, dtype="float64")
    valid_entry = entry_price_ffill.notna() & (entry_price_ffill.abs() > FLOAT_TOLERANCE)
    mask_sell_valid = sell_exec & valid_entry
    trade_return.loc[mask_sell_valid] = sell_price.loc[mask_sell_valid] / entry_price_ffill.loc[mask_sell_valid] - 1
    trade_return.loc[sell_exec & (~valid_entry)] = 0.0
    return trade_return


def _infer_exec_flags_close(
    df: pd.DataFrame,
    *,
    allow_intraday: bool,
) -> tuple[pd.Series, pd.Series]:
    if "buy_price" in df.columns and "sell_price" in df.columns:
        buy_exec = pd.to_numeric(df["buy_price"], errors="coerce").notna()
        sell_exec = pd.to_numeric(df["sell_price"], errors="coerce").notna()
        return buy_exec, sell_exec
    direction = normalize_direction_series(df[SIGNAL_COL_DIRECTION])
    entry = direction.shift(1).eq(DIRECTION_BUY)
    exit_ = direction.eq(DIRECTION_SELL)
    prev_pos = df["position"].shift(1).fillna(0).astype(int)
    buy_exec = (prev_pos == 0) & entry
    if allow_intraday:
        sell_exec = ((prev_pos == 1) & exit_) | ((prev_pos == 0) & entry & exit_)
    else:
        sell_exec = (prev_pos == 1) & exit_
    return buy_exec, sell_exec


def _infer_exec_flags_next_open(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    if "buy_price" in df.columns and "sell_price" in df.columns:
        buy_exec = pd.to_numeric(df["buy_price"], errors="coerce").notna()
        sell_exec = pd.to_numeric(df["sell_price"], errors="coerce").notna()
        return buy_exec, sell_exec
    direction = normalize_direction_series(df[SIGNAL_COL_DIRECTION])
    prev_pos = df["position"].shift(1).fillna(0).astype(int)
    buy_exec = direction.shift(1).eq(DIRECTION_BUY) & (prev_pos == 0)
    sell_exec = direction.shift(1).eq(DIRECTION_SELL) & (prev_pos == 1)
    return buy_exec, sell_exec


def add_position_and_returns_cash(
    df: pd.DataFrame,
    *,
    initial_capital: float,
    allow_intraday: bool | None = None,
    execution_policy=None,
    cfg=None,
) -> pd.DataFrame:
    """
    基于现金/持仓的净值计算（含交易成本与股数）。
    """
    if cfg is None:
        raise ConfigurationError("add_position_and_returns_cash 需要显式传入 cfg。")
    tc = get_tc(cfg)
    df = df.copy()
    stock_code_val = None
    stock_name_val = None
    if "stock_code" in df.columns and not df["stock_code"].empty:
        stock_code_val = str(df["stock_code"].iloc[0]).strip()
    if "stock_name" in df.columns and not df["stock_name"].empty:
        stock_name_val = str(df["stock_name"].iloc[0]).strip()
    if "trade_date" in df.columns:
        if not pd.api.types.is_datetime64_any_dtype(df["trade_date"]):
            df["trade_date"] = pd.to_datetime(df["trade_date"], errors="raise").dt.normalize()
        if not df["trade_date"].is_monotonic_increasing:
            df = df.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
        elif not isinstance(df.index, pd.RangeIndex):
            df = df.reset_index(drop=True)
    else:
        df = df.reset_index(drop=True)

    policy = execution_policy
    if policy is None:
        raise ConfigurationError("execution_policy 不能为空：请显式传入 execution_policy。")
    if allow_intraday is None:
        allow_intraday = bool(policy.allow_intraday)
    buy_timing = _normalize_buy_timing(policy)

    open_arr = pd.to_numeric(df["open"], errors="coerce").fillna(0.0).to_numpy(dtype="float64", copy=False)
    close_arr = pd.to_numeric(df["close"], errors="coerce").fillna(0.0).to_numpy(dtype="float64", copy=False)
    high_arr = pd.to_numeric(df["high"], errors="coerce").fillna(0.0).to_numpy(dtype="float64", copy=False)
    low_arr = pd.to_numeric(df["low"], errors="coerce").fillna(0.0).to_numpy(dtype="float64", copy=False)
    vol_arr = None
    if "volume" in df.columns:
        vol_arr = pd.to_numeric(df["volume"], errors="coerce").fillna(0.0).to_numpy(dtype="float64", copy=False)
    direction = normalize_direction_series(df[SIGNAL_COL_DIRECTION])
    df[SIGNAL_COL_DIRECTION] = direction
    entry, exit_, allow_intraday = _build_entry_exit_from_direction(
        direction,
        buy_timing=buy_timing,
        sell_timing=str(getattr(policy, "sell_timing", "")),
        allow_intraday=allow_intraday,
    )

    lot_size = max(int(cfg.portfolio.lot_size or DEFAULT_LOT_SIZE), 1)
    cash_buffer_pct = float(getattr(cfg.portfolio, "cash_buffer_pct", 0.0) or 0.0)
    allow_partial_fill = bool(getattr(cfg.portfolio, "allow_partial_fill", True))
    cons = cfg.trade_constraints

    n = len(df)
    if n == 0:
        df["position"] = np.zeros(0, dtype=int)
        df["shares"] = np.zeros(0, dtype=int)
        df["buy_price"] = np.array([], dtype="float64")
        df["sell_price"] = np.array([], dtype="float64")
        df["cash"] = np.array([], dtype="float64")
        df["position_value_abs"] = np.array([], dtype="float64")
        df["position_value"] = np.array([], dtype="float64")
        df["equity"] = np.array([], dtype="float64")
        df["daily_return"] = np.array([], dtype="float64")
        df["net_value"] = np.array([], dtype="float64")
        df["utilization_rate"] = np.array([], dtype="float64")
        df["commission"] = np.array([], dtype="float64")
        df["stamp_tax"] = np.array([], dtype="float64")
        df["slippage_cost"] = np.array([], dtype="float64")
        df["total_cost"] = np.array([], dtype="float64")
        return df

    cost_enabled = is_cost_enabled(cfg)
    sim = _simulate_cash_execution(
        open_arr=open_arr,
        high_arr=high_arr,
        low_arr=low_arr,
        close_arr=close_arr,
        vol_arr=vol_arr,
        entry=entry,
        exit_=exit_,
        initial_capital=initial_capital,
        allow_intraday=allow_intraday,
        buy_timing=buy_timing,
        sell_timing=str(getattr(policy, "sell_timing", "")),
        lot_size=lot_size,
        cash_buffer_pct=cash_buffer_pct,
        allow_partial_fill=allow_partial_fill,
        cons=cons,
        cfg=cfg,
        tc=tc,
        stock_code_val=stock_code_val,
        stock_name_val=stock_name_val,
        cost_enabled=cost_enabled,
        collect_arrays=True,
    )

    accounting = _apply_cash_accounting(
        shares_arr=sim["shares"],
        cash_arr=sim["cash"],
        close_arr=close_arr,
        initial_capital=initial_capital,
    )

    init_cap = float(initial_capital) if float(initial_capital) > 0 else np.nan
    df["position"] = accounting["position"]
    df["shares"] = sim["shares"]
    df["buy_price"] = sim["buy_price"]
    df["sell_price"] = sim["sell_price"]
    df["cash"] = sim["cash"]
    df["position_value_abs"] = accounting["position_value_abs"]
    df["position_value"] = accounting["position_value_abs"] / init_cap
    df["equity"] = accounting["equity"]
    df["daily_return"] = accounting["daily_return"]
    df["net_value"] = accounting["net_value"]
    df["utilization_rate"] = accounting["utilization_rate"]
    df["commission"] = sim["commission"]
    df["stamp_tax"] = sim["stamp_tax"]
    df["slippage_cost"] = sim["slippage_cost"]
    df["total_cost"] = sim["total_cost"]
    buy_exec = pd.Series(~np.isnan(sim["buy_price"]), index=df.index)
    sell_exec = pd.Series(~np.isnan(sim["sell_price"]), index=df.index)
    df["trade_return"] = sim["trade_return"]

    if cost_enabled:
        pre_run = _simulate_cash_execution(
            open_arr=open_arr,
            high_arr=high_arr,
            low_arr=low_arr,
            close_arr=close_arr,
            vol_arr=vol_arr,
            entry=entry,
            exit_=exit_,
            initial_capital=initial_capital,
            allow_intraday=allow_intraday,
            buy_timing=buy_timing,
            sell_timing=str(getattr(policy, "sell_timing", "")),
            lot_size=lot_size,
            cash_buffer_pct=cash_buffer_pct,
            allow_partial_fill=allow_partial_fill,
            cons=cons,
            cfg=cfg,
            tc=tc,
            stock_code_val=stock_code_val,
            stock_name_val=stock_name_val,
            cost_enabled=False,
            collect_arrays=False,
        )
        pre_nv = float(pre_run.get("final_equity", 0.0)) / init_cap if init_cap else np.nan
        post_nv = _safe_last_value(df["net_value"])
        df.attrs["cost_summary"] = _build_cost_summary(
            df,
            buy_exec=buy_exec,
            sell_exec=sell_exec,
            pre_net_value=pre_nv,
            post_net_value=post_nv,
        )
    return df


if _NUMBA_AVAILABLE:

    @njit(cache=True)
    def _calc_position_returns_close_jit(open_arr, close_arr, entry_arr, exit_arr, allow_intraday):
        n = len(open_arr)
        positions = np.zeros(n, dtype=np.int8)
        buy_price = np.empty(n, dtype=np.float64)
        sell_price = np.empty(n, dtype=np.float64)
        daily_return = np.zeros(n, dtype=np.float64)
        trade_return = np.empty(n, dtype=np.float64)
        net_value = np.empty(n, dtype=np.float64)

        buy_price.fill(np.nan)
        sell_price.fill(np.nan)
        trade_return.fill(np.nan)

        prev_pos = 0
        last_entry = np.nan
        net = 1.0

        for i in range(n):
            e = entry_arr[i]
            x = exit_arr[i]

            curr = prev_pos
            if prev_pos == 0 and e:
                if x and (not allow_intraday):
                    curr = 1
                else:
                    curr = 0 if x else 1
            elif prev_pos == 1 and x:
                curr = 0

            positions[i] = curr

            buy_exec = (prev_pos == 0) and e
            if allow_intraday:
                sell_exec = ((prev_pos == 1) and x) or ((prev_pos == 0) and e and x)
            else:
                sell_exec = (prev_pos == 1) and x

            if buy_exec:
                buy_price[i] = open_arr[i]
                last_entry = open_arr[i]
            if sell_exec:
                sell_price[i] = close_arr[i]

            dr = 0.0
            if buy_exec:
                o = open_arr[i]
                if o != 0:
                    dr = close_arr[i] / o - 1.0
            elif prev_pos == 1:
                if i > 0:
                    c_prev = close_arr[i - 1]
                    if c_prev != 0:
                        dr = close_arr[i] / c_prev - 1.0

            daily_return[i] = dr
            net = net * (1.0 + dr)
            net_value[i] = net

            if sell_exec:
                if (not np.isnan(last_entry)) and last_entry != 0:
                    trade_return[i] = sell_price[i] / last_entry - 1.0
                else:
                    trade_return[i] = 0.0

            prev_pos = curr

        return positions, buy_price, sell_price, daily_return, trade_return, net_value

else:

    def _calc_position_returns_close_jit(open_arr, close_arr, entry_arr, exit_arr, allow_intraday):
        raise ConfigurationError("numba not available")


def add_position_and_returns_close_jit(df: pd.DataFrame, *, allow_intraday: bool = False) -> pd.DataFrame:
    """
    add_position_and_returns_close 的 numba 版本（需要 numba）。
    """
    if not _NUMBA_AVAILABLE:
        raise ConfigurationError("numba not available")

    df = df.copy()
    if COL_TRADE_DATE in df.columns:
        if not pd.api.types.is_datetime64_any_dtype(df[COL_TRADE_DATE]):
            df[COL_TRADE_DATE] = pd.to_datetime(df[COL_TRADE_DATE], errors="raise").dt.normalize()
        if not df[COL_TRADE_DATE].is_monotonic_increasing:
            df = df.sort_values(COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)
        elif not isinstance(df.index, pd.RangeIndex):
            df = df.reset_index(drop=True)
    else:
        df = df.reset_index(drop=True)

    direction = normalize_direction_series(df[SIGNAL_COL_DIRECTION])
    df[SIGNAL_COL_DIRECTION] = direction
    entry, exit_, allow_intraday = _build_entry_exit_from_direction(
        direction,
        buy_timing="next_open",
        sell_timing="signal_close",
        allow_intraday=allow_intraday,
    )
    entry = entry.astype(np.bool_, copy=False)
    exit_ = exit_.astype(np.bool_, copy=False)

    open_arr = pd.to_numeric(df["open"], errors="raise").to_numpy(dtype="float64", copy=False)
    close_arr = pd.to_numeric(df["close"], errors="raise").to_numpy(dtype="float64", copy=False)

    positions, buy_price, sell_price, daily_return, trade_return, net_value = _calc_position_returns_close_jit(
        open_arr, close_arr, entry, exit_, bool(allow_intraday)
    )

    df["position"] = positions
    df["buy_price"] = buy_price
    df["sell_price"] = sell_price
    df["daily_return"] = daily_return
    df["net_value"] = net_value
    df["trade_return"] = trade_return
    return df


def add_position_and_returns_close_auto(
    df: pd.DataFrame,
    *,
    execution_policy=None,
    cfg=None,
) -> pd.DataFrame:
    """
    根据配置选择 numba / 纯 Python 版本。
    """
    global _NET_VALUE_JIT_WARNED
    if cfg is None:
        raise ConfigurationError("add_position_and_returns_close_auto 需要显式传入 cfg。")
    use_jit = bool(cfg.performance.net_value_jit)
    if execution_policy is None:
        raise ConfigurationError("add_position_and_returns_close_auto 需要显式传入 execution_policy。")
    policy = execution_policy
    buy_timing = _normalize_buy_timing(policy)

    allow_intraday = bool(getattr(policy, "allow_intraday", False))
    if policy.sell_timing == "next_open":
        out = add_position_and_returns(df, execution_policy=policy, apply_costs=False, cfg=cfg)
        buy_exec, sell_exec = _infer_exec_flags_next_open(out)
        pre_nv = _safe_last_value(out["net_value"]) if "net_value" in out.columns else np.nan
        if is_cost_enabled(cfg):
            out = _apply_costs_rate(out, buy_exec=buy_exec, sell_exec=sell_exec, cfg=cfg)
            out["trade_return"] = _apply_trade_return_cost_approx(
                out["trade_return"],
                buy_exec=buy_exec,
                sell_exec=sell_exec,
                cfg=cfg,
            )
        post_nv = _safe_last_value(out["net_value"]) if "net_value" in out.columns else np.nan
        out.attrs["cost_summary"] = _build_cost_summary(
            out,
            buy_exec=buy_exec,
            sell_exec=sell_exec,
            pre_net_value=pre_nv,
            post_net_value=post_nv,
        )
        return out

    out: pd.DataFrame | None = None
    if use_jit and _NUMBA_AVAILABLE and buy_timing == "next_open":
        try:
            out = add_position_and_returns_close_jit(df, allow_intraday=allow_intraday)
        except Exception as e:
            if not _NET_VALUE_JIT_WARNED:
                log_warn(f"add_position_and_returns_close_jit 失败，已回退到纯 Python：{e}")
                _NET_VALUE_JIT_WARNED = True
    elif use_jit and buy_timing != "next_open":
        if not _NET_VALUE_JIT_WARNED:
            log_warn("NET_VALUE_JIT=1 但 buy_timing=signal_close 尚未提供 JIT 版本，已回退到纯 Python。")
            _NET_VALUE_JIT_WARNED = True
    elif use_jit and (not _NUMBA_AVAILABLE):
        if not _NET_VALUE_JIT_WARNED:
            log_warn("NET_VALUE_JIT=1 但未安装 numba，已回退到纯 Python。")
            _NET_VALUE_JIT_WARNED = True

    if out is None:
        out = add_position_and_returns_close(
            df,
            allow_intraday=allow_intraday,
            execution_policy=policy,
            apply_costs=False,
            cfg=cfg,
        )

    buy_exec, sell_exec = _infer_exec_flags_close(out, allow_intraday=allow_intraday)
    pre_nv = _safe_last_value(out["net_value"]) if "net_value" in out.columns else np.nan
    if is_cost_enabled(cfg):
        out = _apply_costs_rate(out, buy_exec=buy_exec, sell_exec=sell_exec, cfg=cfg)
        out["trade_return"] = _apply_trade_return_cost_approx(
            out["trade_return"],
            buy_exec=buy_exec,
            sell_exec=sell_exec,
            cfg=cfg,
        )
    post_nv = _safe_last_value(out["net_value"]) if "net_value" in out.columns else np.nan
    out.attrs["cost_summary"] = _build_cost_summary(
        out,
        buy_exec=buy_exec,
        sell_exec=sell_exec,
        pre_net_value=pre_nv,
        post_net_value=post_nv,
    )

    return out


def add_position_and_returns_close(
    df: pd.DataFrame,
    *,
    allow_intraday: bool | None = None,
    execution_policy=None,
    apply_costs: bool = True,
    cfg=None,
) -> pd.DataFrame:
    """
    计算日收益率：
    - 买入信号第二天开盘买
    - 卖出信号当日收盘卖
    """
    df = df.copy()
    if "trade_date" in df.columns:
        if not pd.api.types.is_datetime64_any_dtype(df["trade_date"]):
            df["trade_date"] = pd.to_datetime(df["trade_date"], errors="raise").dt.normalize()
        if not df["trade_date"].is_monotonic_increasing:
            df = df.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
        elif not isinstance(df.index, pd.RangeIndex):
            df = df.reset_index(drop=True)
    else:
        df = df.reset_index(drop=True)
    if cfg is None:
        raise ConfigurationError("add_position_and_returns_close 需要显式传入 cfg。")
    if execution_policy is None:
        raise ConfigurationError("add_position_and_returns_close 需要显式传入 execution_policy。")
    if allow_intraday is None:
        allow_intraday = bool(execution_policy.allow_intraday)
    buy_timing = _normalize_buy_timing(execution_policy)

    direction = normalize_direction_series(df[SIGNAL_COL_DIRECTION])
    df[SIGNAL_COL_DIRECTION] = direction
    entry, exit_, allow_intraday = _build_entry_exit_from_direction(
        direction,
        buy_timing=buy_timing,
        sell_timing=str(getattr(execution_policy, "sell_timing", "")),
        allow_intraday=allow_intraday,
    )
    df["entry"] = pd.Series(entry, index=df.index, dtype=bool)
    df["exit"] = pd.Series(exit_, index=df.index, dtype=bool)

    open_arr = pd.to_numeric(df["open"], errors="raise").to_numpy(dtype="float64", copy=False)
    close_arr = pd.to_numeric(df["close"], errors="raise").to_numpy(dtype="float64", copy=False)
    positions, buy_exec, sell_exec, daily_return = compute_positions_and_returns(
        open_arr,
        close_arr,
        entry,
        exit_,
        allow_intraday=bool(allow_intraday),
        buy_timing=buy_timing,
        sell_timing=str(getattr(execution_policy, "sell_timing", "")),
    )

    df["position"] = pd.Series(positions, index=df.index, dtype=int)
    buy_exec_ser = pd.Series(buy_exec, index=df.index, dtype=bool)
    sell_exec_ser = pd.Series(sell_exec, index=df.index, dtype=bool)
    df["buy_price"] = _buy_exec_price_series(df, buy_exec=buy_exec_ser, buy_timing=buy_timing)
    df["sell_price"] = df["close"].where(sell_exec_ser, np.nan)
    df["daily_return"] = pd.Series(daily_return, index=df.index, dtype="float64")
    df["net_value"] = _stable_net_value(df["daily_return"])
    df["trade_return"] = _build_trade_return(
        df["buy_price"],
        df["sell_price"],
        sell_exec=sell_exec_ser,
    )

    if apply_costs:
        df = _apply_costs_rate(df, buy_exec=buy_exec_ser, sell_exec=sell_exec_ser, cfg=cfg)
        df["trade_return"] = _apply_trade_return_cost_approx(
            df["trade_return"],
            buy_exec=buy_exec_ser,
            sell_exec=sell_exec_ser,
            cfg=cfg,
        )

    df.drop(columns=["entry", "exit"], inplace=True)
    return df


__all__ = [
    "add_position_and_returns",
    "add_position_and_returns_cash",
    "add_position_and_returns_close",
    "add_position_and_returns_close_auto",
    "add_position_and_returns_close_jit",
]
