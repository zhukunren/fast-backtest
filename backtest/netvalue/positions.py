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
from core.exceptions import ConfigurationError, DataValidationError
from core.logging import log_warn
from core.invariants import ensure_trade_date_normalized
from runtime_lifecycle.process_reset import register_reset_callback
from core.returns_calculator import compute_positions_and_returns
from core.normalizers import normalize_direction_series

from ..constraints import is_limit_locked, is_no_trade_day, max_trade_qty
from ..costs import apply_slippage, cost_from_config, get_tc, is_cost_enabled
from trading.lot_rules import buy_qty_step, normalize_buy_qty, normalize_sell_qty

class NetValueRuntime:
    """Own net-value JIT warning and compiled-function state for one runtime scope."""

    def __init__(self) -> None:
        self.jit_warned = False
        self.close_jit_resolved = False
        self.calc_position_returns_close_jit = None

    def reset_jit_warning(self) -> None:
        self.jit_warned = False

    def warn_once(self, message: str) -> None:
        if not self.jit_warned:
            log_warn(message)
            self.jit_warned = True

    def get_close_return_jit(self):
        if self.close_jit_resolved:
            return self.calc_position_returns_close_jit
        self.close_jit_resolved = True
        self.calc_position_returns_close_jit = _compile_close_return_jit()
        return self.calc_position_returns_close_jit


_NET_VALUE_RUNTIME = NetValueRuntime()


def create_net_value_runtime() -> NetValueRuntime:
    """Create an isolated net-value runtime for tests or explicit embedding."""
    return NetValueRuntime()


def reset_net_value_jit_warning() -> None:
    """重置 JIT 告警标记（用于多次运行的全局状态隔离）。"""
    _NET_VALUE_RUNTIME.reset_jit_warning()


register_reset_callback(
    "backtest.netvalue.positions.reset_net_value_jit_warning",
    reset_net_value_jit_warning,
    default=True,
)


def _use_net_value_jit(cfg=None) -> bool:
    performance = getattr(cfg, "performance", None)
    return bool(getattr(performance, "net_value_jit", False))


def _compile_close_return_jit():
    try:
        from numba import njit
    except Exception:
        return None

    @njit(cache=True)
    def _compiled_close_returns(open_arr, close_arr, entry_arr, exit_arr, allow_intraday):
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
            terminal_flat = (i == n - 1) and (prev_pos == 0) and e and x and (not allow_intraday)

            curr = prev_pos
            if prev_pos == 0 and e:
                if x and (not allow_intraday):
                    curr = 0 if terminal_flat else 1
                else:
                    curr = 0 if x else 1
            elif prev_pos == 1 and x:
                curr = 0

            positions[i] = curr

            buy_exec = (prev_pos == 0) and e
            if allow_intraday:
                sell_exec = ((prev_pos == 1) and x) or ((prev_pos == 0) and e and x)
            else:
                sell_exec = ((prev_pos == 1) and x) or terminal_flat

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

    return _compiled_close_returns


def _get_close_return_jit(*, runtime: NetValueRuntime | None = None):
    state_runtime = _NET_VALUE_RUNTIME if runtime is None else runtime
    return state_runtime.get_close_return_jit()


def _stable_net_value(daily_returns: pd.Series | np.ndarray) -> np.ndarray:
    growth = np.asarray(1.0 + np.asarray(daily_returns, dtype="float64"), dtype=np.longdouble)
    return np.cumprod(growth, dtype=np.longdouble).astype("float64")


def _prepare_trade_frame(df: pd.DataFrame, *, date_col: str = COL_TRADE_DATE) -> pd.DataFrame:
    out = df.copy()
    if date_col in out.columns:
        out = ensure_trade_date_normalized(out, col=date_col)
        date_series = out[date_col]
        if not date_series.is_monotonic_increasing:
            out = out.sort_values(date_col, kind="mergesort")
        if not isinstance(out.index, pd.RangeIndex):
            out = out.reset_index(drop=True)
        return _clip_trailing_price_nan_rows(out)
    if not isinstance(out.index, pd.RangeIndex):
        return _clip_trailing_price_nan_rows(out.reset_index(drop=True))
    return _clip_trailing_price_nan_rows(out)


def _clip_trailing_price_nan_rows(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty or "open" not in df.columns or "close" not in df.columns:
        return df
    open_valid = pd.to_numeric(df["open"], errors="coerce").notna()
    close_valid = pd.to_numeric(df["close"], errors="coerce").notna()
    price_valid = open_valid | close_valid
    if not bool(price_valid.any()):
        return df
    last_valid_pos = int(np.flatnonzero(price_valid.to_numpy(dtype=bool, copy=False))[-1])
    if last_valid_pos >= len(df) - 1:
        return df
    return df.iloc[: last_valid_pos + 1].reset_index(drop=True)


def _build_entry_exit_from_direction(
    direction: pd.Series,
    *,
    buy_timing: str,
    sell_timing: str,
    allow_intraday: bool,
    shift_t1_sell: bool = False,
) -> tuple[np.ndarray, np.ndarray, bool]:
    buy_timing = str(buy_timing).strip().lower() or "next_open"
    if buy_timing == "signal_close":
        entry = direction.eq(DIRECTION_BUY).fillna(False).to_numpy(dtype=bool)
    else:
        entry = direction.shift(1).eq(DIRECTION_BUY).fillna(False).to_numpy(dtype=bool)
    if str(sell_timing).lower() == "next_open":
        exit_ = direction.shift(1).eq(DIRECTION_SELL).fillna(False).to_numpy(dtype=bool, copy=True)
        allow_intraday = False
    else:
        exit_ = direction.eq(DIRECTION_SELL).fillna(False).to_numpy(dtype=bool, copy=True)
        if bool(shift_t1_sell) or (not allow_intraday):
            conflict_pos = np.flatnonzero(entry & exit_)
            for pos in conflict_pos:
                next_pos = int(pos) + 1
                if next_pos < len(exit_):
                    exit_[pos] = False
                    exit_[next_pos] = True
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


def _require_portfolio_fraction(value: object, *, name: str) -> float:
    try:
        pct = float(value)
    except Exception as exc:
        raise ConfigurationError(f"{name} 非法，必须是 (0, 1] 区间内的数值。") from exc
    if not (0.0 < pct <= 1.0):
        raise ConfigurationError(f"{name}={pct} 非法，必须在 (0, 1] 区间内。")
    return pct


def _resolve_slot_like_single_position_ratio(
    *,
    initial_capital: float,
    portfolio_initial_capital: float | None,
    max_single_position_pct: float,
) -> float:
    """Translate portfolio-level cap into a slot-level rolling cap ratio.

    Slot-like engines execute each slot with its own cash bucket. To keep
    `max_single_position_pct` aligned with legacy's rolling-slot semantics,
    rescale the ratio by the implicit slot count so the effective position cap
    can grow with the slot equity instead of freezing at an absolute amount.
    """
    slot_capital = float(initial_capital)
    total_capital = float(portfolio_initial_capital if portfolio_initial_capital is not None else initial_capital)
    if not np.isfinite(slot_capital) or slot_capital <= 0:
        return float(max_single_position_pct)
    if not np.isfinite(total_capital) or total_capital <= 0:
        return float(max_single_position_pct)
    slot_count = total_capital / slot_capital
    rounded_slot_count = round(slot_count)
    if np.isclose(slot_count, rounded_slot_count, rtol=0.0, atol=1e-9):
        slot_count = float(rounded_slot_count)
    slot_count = max(float(slot_count), 1.0)
    return min(float(max_single_position_pct) * slot_count, 1.0)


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


def _apply_position_costs(
    df: pd.DataFrame,
    *,
    buy_exec: pd.Series,
    sell_exec: pd.Series,
    cfg,
) -> pd.DataFrame:
    if not is_cost_enabled(cfg):
        return df
    df = _apply_costs_rate(
        df,
        buy_exec=buy_exec,
        sell_exec=sell_exec,
        cfg=cfg,
    )
    df["trade_return"] = _apply_trade_return_cost_approx(
        df["trade_return"],
        buy_exec=buy_exec,
        sell_exec=sell_exec,
        cfg=cfg,
    )
    return df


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
    stock_code: str | None = None,
) -> tuple[int, float, float, float, float, float]:
    qty_limit = normalize_buy_qty(stock_code, qty_limit, lot_size=lot_size)
    if cash <= FLOAT_TOLERANCE or qty_limit <= 0 or exec_price <= FLOAT_TOLERANCE:
        return 0, 0.0, 0.0, 0.0, 0.0, 0.0

    best_qty = 0
    best_tuple = (0.0, 0.0, 0.0, 0.0, 0.0)
    left = 1
    step = buy_qty_step(stock_code, lot_size=lot_size)
    right = qty_limit // step
    while left <= right:
        mid = (left + right) // 2
        qty = normalize_buy_qty(stock_code, mid * step, lot_size=lot_size)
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
    cons,
    cfg,
    tc,
    cost_enabled: bool,
    max_single_position_ratio: float | None = None,
    collect_arrays: bool = True,
) -> dict:
    n = len(open_arr)
    cash = float(initial_capital)
    shares = 0
    pending_sell = False
    pending_sell_price_type = "open" if str(sell_timing).lower() == "next_open" else "close"
    active_stock_code: str | None = None

    shares_arr = np.zeros(n, dtype=int) if collect_arrays else None
    cash_arr = np.zeros(n, dtype="float64") if collect_arrays else None
    buy_price = np.full(n, np.nan) if collect_arrays else None
    sell_price = np.full(n, np.nan) if collect_arrays else None
    commission_arr = np.zeros(n, dtype="float64") if collect_arrays else None
    stamp_arr = np.zeros(n, dtype="float64") if collect_arrays else None
    slippage_arr = np.zeros(n, dtype="float64") if collect_arrays else None
    total_cost_arr = np.zeros(n, dtype="float64") if collect_arrays else None
    trade_return_arr = np.full(n, np.nan, dtype="float64") if collect_arrays else None
    fill_events: list[dict[str, object]] = [] if collect_arrays else []
    order_events: list[dict[str, object]] = [] if collect_arrays else []

    prev_close_np = np.empty(n, dtype="float64")
    if n > 0:
        prev_close_np[0] = 0.0
    if n > 1:
        prev_close_np[1:] = close_arr[:-1]

    buy_timing = str(buy_timing).strip().lower() or "next_open"
    cycle_buy_cash = 0.0
    cycle_sell_cash = 0.0
    fill_event_seq = 0
    order_event_seq = 0
    max_gross_exposure = _require_portfolio_fraction(
        getattr(cfg.portfolio, "max_gross_exposure", 1.0),
        name="portfolio.max_gross_exposure",
    )
    single_position_cap_ratio = None if max_single_position_ratio is None else float(max_single_position_ratio)

    def _cap_budget_for_single_position(*, budget: float, equity_est: float, invested: float) -> float:
        if single_position_cap_ratio is None:
            return budget
        max_position_value = max(equity_est * single_position_cap_ratio, 0.0)
        remaining_single_cap = max(max_position_value - invested, 0.0)
        return min(budget, remaining_single_cap)

    def _resolve_buy_budget(*, cash_value: float, shares_value: int, close_price: float) -> float:
        equity_est = cash_value + shares_value * close_price
        target_total = equity_est * max_gross_exposure
        invested = shares_value * close_price
        remaining_target = max(target_total - invested, 0.0)
        budget = min(cash_value * (1 - cash_buffer_pct), remaining_target)
        return _cap_budget_for_single_position(
            budget=budget,
            equity_est=equity_est,
            invested=invested,
        )

    def _lot_sized_buy_qty(*, budget: float, exec_price: float) -> int:
        if budget <= 0 or exec_price <= 0:
            return 0
        qty = int(budget // exec_price)
        return normalize_buy_qty(row_stock_code_val, qty, lot_size=lot_size)

    def _resolve_text(arr: np.ndarray | None, idx: int) -> str:
        if arr is None or idx < 0 or idx >= len(arr):
            return ""
        val = arr[idx]
        if val is None:
            return ""
        text = str(val).strip()
        if not text or text.lower() == "nan":
            return ""
        return text

    def _append_fill_event(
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
        nonlocal fill_event_seq
        if not collect_arrays or qty <= 0:
            return
        fill_event_seq += 1
        cash_delta = float(cash_after) - float(cash_before)
        fill_events.append(
            {
                "_slot_event_seq": int(fill_event_seq),
                "trade_date": _resolve_text(trade_date_arr, idx),
                "stock_code": _resolve_text(stock_code_arr, idx),
                "stock_name": _resolve_text(stock_name_arr, idx),
                "side": str(side),
                "qty": int(qty),
                "price": float(exec_price),
                "commission": float(commission),
                "stamp_tax": float(stamp_tax),
                "slippage_cost": float(slippage_cost),
                "total_cost": float(total_cost),
                "cash_delta": float(cash_delta),
                "cash_before": float(cash_before),
                "cash_after": float(cash_after),
                "shares_before": int(shares_before),
                "shares_after": int(shares_after),
                "exec_price_type": str(exec_price_type),
                "source": "strategy",
                "note": str(note or ""),
            }
        )

    def _append_order_event(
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
        nonlocal order_event_seq
        if not collect_arrays:
            return
        order_event_seq += 1
        order_events.append(
            {
                "_slot_event_seq": int(order_event_seq),
                "trade_date": _resolve_text(trade_date_arr, idx),
                "stock_code": _resolve_text(stock_code_arr, idx),
                "stock_name": _resolve_text(stock_name_arr, idx),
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

    for i in range(n):
        row_stock_code_val = _resolve_text(stock_code_arr, i) or None
        row_stock_name_val = _resolve_text(stock_name_arr, i) or None
        if shares <= 0 and pending_sell:
            pending_sell = False
            pending_sell_price_type = "open" if str(sell_timing).lower() == "next_open" else "close"
        if shares <= 0:
            active_stock_code = None
        elif stock_code_arr is not None:
            if not row_stock_code_val:
                trade_date_text = _resolve_text(trade_date_arr, i)
                raise DataValidationError(
                    "slot cash executor detected missing stock_code while shares remain: "
                    f"held={active_stock_code!r}, trade_date={trade_date_text!r}."
                )
            if active_stock_code and row_stock_code_val != active_stock_code:
                trade_date_text = _resolve_text(trade_date_arr, i)
                raise DataValidationError(
                    "slot cash executor detected stock_code switch while a sell is pending or shares remain: "
                    f"held={active_stock_code!r}, row={row_stock_code_val!r}, trade_date={trade_date_text!r}. "
                    "This would price the existing position with another stock's bar."
                )
            if active_stock_code is None and row_stock_code_val:
                active_stock_code = row_stock_code_val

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
            buy_price_type = "close" if buy_timing == "signal_close" else "open"
            raw_buy_price = close_price if buy_timing == "signal_close" else open_price
            buy_exec_price = apply_slippage(raw_buy_price, "buy", tc.slippage_bps if cost_enabled else 0.0)
            budget = _resolve_buy_budget(
                cash_value=cash,
                shares_value=shares,
                close_price=close_arr[i],
            )
            requested_buy_qty = _lot_sized_buy_qty(budget=budget, exec_price=buy_exec_price)
            if cons.enable_no_trade_day and is_no_trade_day(
                open_price=open_price,
                high_price=high_price,
                low_price=low_price,
                close_price=close_price,
                volume=volume,
            ):
                _append_order_event(
                    idx=i,
                    side="buy",
                    qty=requested_buy_qty,
                    filled_qty=0,
                    price=buy_exec_price,
                    status="skipped",
                    reason="no_trade_day",
                    cash_before=float(cash),
                    cash_after=float(cash),
                    shares_before=int(shares),
                    shares_after=int(shares),
                    exec_price_type=buy_price_type,
                )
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
                stock_code=row_stock_code_val,
                stock_name=row_stock_name_val,
            ):
                _append_order_event(
                    idx=i,
                    side="buy",
                    qty=requested_buy_qty,
                    filled_qty=0,
                    price=buy_exec_price,
                    status="skipped",
                    reason="limit_locked",
                    cash_before=float(cash),
                    cash_after=float(cash),
                    shares_before=int(shares),
                    shares_after=int(shares),
                    exec_price_type=buy_price_type,
                )
                buy_exec = False

        if buy_exec:
            open_price = open_arr[i]
            exec_price = apply_slippage(open_price, "buy", tc.slippage_bps if cost_enabled else 0.0)
            if buy_timing == "signal_close":
                open_price = close_arr[i]
                exec_price = apply_slippage(open_price, "buy", tc.slippage_bps if cost_enabled else 0.0)
            budget = _resolve_buy_budget(
                cash_value=cash,
                shares_value=shares,
                close_price=close_arr[i],
            )
            qty = _lot_sized_buy_qty(budget=budget, exec_price=exec_price)
            requested_qty = int(max(qty, 0))
            if cons.enable_volume_limit and vol_arr is not None:
                max_qty = max_trade_qty(
                    volume=vol_arr[i],
                    participation_rate=float(cons.max_participation_rate),
                    lot_size=lot_size,
                    stock_code=row_stock_code_val,
                    side="buy",
                )
                if max_qty > 0:
                    qty = min(qty, max_qty)
                else:
                    qty = 0
            if requested_qty > 0 and qty <= 0 and cons.enable_volume_limit and vol_arr is not None:
                _append_order_event(
                    idx=i,
                    side="buy",
                    qty=requested_qty,
                    filled_qty=0,
                    price=exec_price,
                    status="skipped",
                    reason="volume_limit",
                    cash_before=float(cash),
                    cash_after=float(cash),
                    shares_before=int(shares),
                    shares_after=int(shares),
                    exec_price_type="close" if buy_timing == "signal_close" else "open",
                )
            elif requested_qty <= 0:
                _append_order_event(
                    idx=i,
                    side="buy",
                    qty=0,
                    filled_qty=0,
                    price=exec_price,
                    status="skipped",
                    reason="below_lot_size" if budget > 0 and exec_price > 0 else "qty<=0",
                    cash_before=float(cash),
                    cash_after=float(cash),
                    shares_before=int(shares),
                    shares_after=int(shares),
                    exec_price_type="close" if buy_timing == "signal_close" else "open",
                )

            if qty > 0:
                requested_qty = int(qty)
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
                        stock_code=row_stock_code_val,
                    )
                    needed = notional + total_cost if qty > 0 else 0.0
                elif needed > cash:
                    _append_order_event(
                        idx=i,
                        side="buy",
                        qty=requested_qty,
                        filled_qty=0,
                        price=exec_price,
                        status="rejected",
                        reason="insufficient_cash",
                        cash_before=float(cash),
                        cash_after=float(cash),
                        shares_before=int(shares),
                        shares_after=int(shares),
                        exec_price_type="close" if buy_timing == "signal_close" else "open",
                    )
                if needed > 0 and needed <= cash and qty > 0:
                    cash_before = float(cash)
                    shares_before = int(shares)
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
                    _append_fill_event(
                        idx=i,
                        side="buy",
                        qty=qty,
                        exec_price=exec_price,
                        commission=commission,
                        stamp_tax=stamp_tax,
                        slippage_cost=slippage_cost,
                        total_cost=total_cost,
                        cash_before=cash_before,
                        cash_after=float(cash),
                        shares_before=shares_before,
                        shares_after=int(shares),
                        exec_price_type="close" if buy_timing == "signal_close" else "open",
                    )
                    if shares_before <= 0:
                        active_stock_code = row_stock_code_val
                    _append_order_event(
                        idx=i,
                        side="buy",
                        qty=requested_qty,
                        filled_qty=int(qty),
                        price=exec_price,
                        status="filled",
                        reason="partial_fill" if int(qty) < requested_qty else "",
                        cash_before=cash_before,
                        cash_after=float(cash),
                        shares_before=shares_before,
                        shares_after=int(shares),
                        exec_price_type="close" if buy_timing == "signal_close" else "open",
                    )
                    buy_filled = True
                elif requested_qty > 0 and allow_partial_fill and qty <= 0:
                    _append_order_event(
                        idx=i,
                        side="buy",
                        qty=requested_qty,
                        filled_qty=0,
                        price=exec_price,
                        status="rejected",
                        reason="insufficient_cash",
                        cash_before=float(cash),
                        cash_after=float(cash),
                        shares_before=int(shares),
                        shares_after=int(shares),
                        exec_price_type="close" if buy_timing == "signal_close" else "open",
                    )

        if buy_filled and pending_sell_on_buy:
            pending_sell = True
            pending_sell_price_type = "open"

        if sell_exec and shares > 0:
            open_price = open_arr[i]
            high_price = high_arr[i]
            low_price = low_arr[i]
            close_price = close_arr[i]
            volume = vol_arr[i] if vol_arr is not None else None
            _pc = prev_close_np[i]
            prev_close = None if (np.isnan(_pc) if isinstance(_pc, float) else False) else _pc
            sell_price_type = (
                pending_sell_price_type
                if pending_sell
                else ("open" if str(sell_timing).lower() == "next_open" else "close")
            )
            sell_price_raw = open_price if sell_price_type == "open" else close_price
            if cons.enable_no_trade_day and is_no_trade_day(
                open_price=open_price,
                high_price=high_price,
                low_price=low_price,
                close_price=close_price,
                volume=volume,
            ):
                _append_order_event(
                    idx=i,
                    side="sell",
                    qty=int(shares),
                    filled_qty=0,
                    price=float(sell_price_raw),
                    status="skipped",
                    reason="no_trade_day",
                    cash_before=float(cash),
                    cash_after=float(cash),
                    shares_before=int(shares),
                    shares_after=int(shares),
                    exec_price_type=sell_price_type,
                )
                sell_exec = False
                pending_sell = True
                pending_sell_price_type = "open"
            elif cons.enable_limit and is_limit_locked(
                open_price=open_price,
                high_price=high_price,
                low_price=low_price,
                close_price=close_price,
                prev_close=prev_close,
                limit_up_pct=cons.limit_up_pct,
                limit_down_pct=cons.limit_down_pct,
                side="sell",
                stock_code=row_stock_code_val,
                stock_name=row_stock_name_val,
            ):
                _append_order_event(
                    idx=i,
                    side="sell",
                    qty=int(shares),
                    filled_qty=0,
                    price=float(sell_price_raw),
                    status="skipped",
                    reason="limit_locked",
                    cash_before=float(cash),
                    cash_after=float(cash),
                    shares_before=int(shares),
                    shares_after=int(shares),
                    exec_price_type=sell_price_type,
                )
                sell_exec = False
                pending_sell = True
                pending_sell_price_type = "open"

        if sell_exec and shares > 0:
            exit_price_type = (
                pending_sell_price_type
                if pending_sell
                else ("open" if str(sell_timing).lower() == "next_open" else "close")
            )
            exit_price_raw = open_arr[i] if exit_price_type == "open" else close_arr[i]
            exec_price = apply_slippage(exit_price_raw, "sell", tc.slippage_bps if cost_enabled else 0.0)
            qty_to_sell = shares
            requested_qty = int(shares)
            if cons.enable_volume_limit and vol_arr is not None:
                max_qty = max_trade_qty(
                    volume=vol_arr[i],
                    participation_rate=float(cons.max_participation_rate),
                    lot_size=lot_size,
                    stock_code=row_stock_code_val,
                    side="sell",
                    position_qty=shares,
                )
                if max_qty > 0:
                    qty_to_sell = min(qty_to_sell, max_qty)
                else:
                    qty_to_sell = 0
            if qty_to_sell <= 0:
                _append_order_event(
                    idx=i,
                    side="sell",
                    qty=requested_qty,
                    filled_qty=0,
                    price=exec_price,
                    status="skipped",
                    reason="volume_limit",
                    cash_before=float(cash),
                    cash_after=float(cash),
                    shares_before=int(shares),
                    shares_after=int(shares),
                    exec_price_type=exit_price_type,
                )
                pending_sell = True
                pending_sell_price_type = "open"
                sell_exec = False
            if sell_exec and qty_to_sell > 0:
                cash_before = float(cash)
                shares_before = int(shares)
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
                _append_fill_event(
                    idx=i,
                    side="sell",
                    qty=qty_to_sell,
                    exec_price=exec_price,
                    commission=commission,
                    stamp_tax=stamp_tax,
                    slippage_cost=slippage_cost,
                    total_cost=total_cost,
                    cash_before=cash_before,
                    cash_after=float(cash),
                    shares_before=shares_before,
                    shares_after=int(shares),
                    exec_price_type=exit_price_type,
                )
                _append_order_event(
                    idx=i,
                    side="sell",
                    qty=requested_qty,
                    filled_qty=int(qty_to_sell),
                    price=exec_price,
                    status="filled",
                    reason="partial_fill" if int(qty_to_sell) < requested_qty else "",
                    cash_before=cash_before,
                    cash_after=float(cash),
                    shares_before=shares_before,
                    shares_after=int(shares),
                    exec_price_type=exit_price_type,
                )
                pending_sell = shares > 0
                pending_sell_price_type = "open" if pending_sell else (
                    "open" if str(sell_timing).lower() == "next_open" else "close"
                )
                if shares <= 0:
                    active_stock_code = None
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
        cash_before = float(cash)
        shares_before = int(shares)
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
        active_stock_code = None
        _append_fill_event(
            idx=n - 1,
            side="sell",
            qty=qty_to_sell,
            exec_price=exec_price,
            commission=commission,
            stamp_tax=stamp_tax,
            slippage_cost=slippage_cost,
            total_cost=total_cost,
            cash_before=cash_before,
            cash_after=float(cash),
            shares_before=shares_before,
            shares_after=0,
            exec_price_type="close",
            note="forced_window_close",
        )
        _append_order_event(
            idx=n - 1,
            side="sell",
            qty=qty_to_sell,
            filled_qty=qty_to_sell,
            price=exec_price,
            status="filled",
            reason="forced_window_close",
            cash_before=cash_before,
            cash_after=float(cash),
            shares_before=shares_before,
            shares_after=0,
            exec_price_type="close",
            note="forced_window_close",
        )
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
            "fill_events": fill_events,
            "order_events": order_events,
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
    try:
        initial_capital_value = float(initial_capital)
    except Exception:
        initial_capital_value = np.nan
    init_cap = (
        initial_capital_value
        if np.isfinite(initial_capital_value) and initial_capital_value > 0
        else np.nan
    )
    daily_return = np.zeros(len(equity_arr), dtype="float64")
    if len(equity_arr) > 0 and np.isfinite(init_cap):
        daily_return[0] = equity_arr[0] / init_cap - 1.0
    if len(equity_arr) > 1:
        prev = equity_arr[:-1]
        curr = equity_arr[1:]
        valid = prev != 0
        daily_return[1:][valid] = curr[valid] / prev[valid] - 1.0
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
    df = _prepare_trade_frame(df, date_col=COL_TRADE_DATE)
    # Pre-compute normalized directions as array to avoid per-row normalize_direction()
    direction = normalize_direction_series(df[SIGNAL_COL_DIRECTION])
    df[SIGNAL_COL_DIRECTION] = direction
    buy_timing = _normalize_buy_timing(execution_policy)
    entry, exit_, allow_intraday = _build_entry_exit_from_direction(
        direction,
        buy_timing=buy_timing,
        sell_timing="next_open",
        allow_intraday=False,
        shift_t1_sell=False,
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
        prefer_jit=_use_net_value_jit(cfg),
    )

    df["position"] = positions
    df["buy_price"] = _buy_exec_price_series(df, buy_exec=buy_exec, buy_timing=buy_timing)
    df["sell_price"] = df["open"].where(sell_exec, np.nan)
    df["daily_return"] = daily_returns
    df["net_value"] = _stable_net_value(daily_returns)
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
        df = _apply_position_costs(
            df,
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


def _attach_cost_summary(
    df: pd.DataFrame,
    *,
    buy_exec: pd.Series,
    sell_exec: pd.Series,
    pre_net_value: float,
) -> pd.DataFrame:
    df.attrs["cost_summary"] = _build_cost_summary(
        df,
        buy_exec=buy_exec,
        sell_exec=sell_exec,
        pre_net_value=pre_net_value,
        post_net_value=_safe_last_value(df["net_value"]) if "net_value" in df.columns else np.nan,
    )
    return df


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


def _infer_exec_flags_from_trade_prices(df: pd.DataFrame) -> tuple[pd.Series, pd.Series] | None:
    if "buy_price" not in df.columns or "sell_price" not in df.columns:
        return None
    buy_exec = pd.to_numeric(df["buy_price"], errors="coerce").notna()
    sell_exec = pd.to_numeric(df["sell_price"], errors="coerce").notna()
    return buy_exec, sell_exec


def _infer_exec_flags_close(
    df: pd.DataFrame,
    *,
    allow_intraday: bool,
) -> tuple[pd.Series, pd.Series]:
    inferred = _infer_exec_flags_from_trade_prices(df)
    if inferred is not None:
        return inferred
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
    inferred = _infer_exec_flags_from_trade_prices(df)
    if inferred is not None:
        return inferred
    direction = normalize_direction_series(df[SIGNAL_COL_DIRECTION])
    prev_pos = df["position"].shift(1).fillna(0).astype(int)
    buy_exec = direction.shift(1).eq(DIRECTION_BUY) & (prev_pos == 0)
    sell_exec = direction.shift(1).eq(DIRECTION_SELL) & (prev_pos == 1)
    return buy_exec, sell_exec


def add_position_and_returns_cash(
    df: pd.DataFrame,
    *,
    initial_capital: float,
    portfolio_initial_capital: float | None = None,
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
    df = _prepare_trade_frame(df, date_col="trade_date")
    policy = execution_policy
    if policy is None:
        raise ConfigurationError("execution_policy 不能为空：请显式传入 execution_policy。")
    if allow_intraday is None:
        allow_intraday = bool(policy.allow_intraday)
    buy_timing = _normalize_buy_timing(policy)
    max_single_position_pct = _require_portfolio_fraction(
        getattr(cfg.portfolio, "max_single_position_pct", 1.0),
        name="portfolio.max_single_position_pct",
    )
    max_single_position_ratio = _resolve_slot_like_single_position_ratio(
        initial_capital=float(initial_capital),
        portfolio_initial_capital=portfolio_initial_capital,
        max_single_position_pct=max_single_position_pct,
    )

    open_arr = pd.to_numeric(df["open"], errors="coerce").fillna(0.0).to_numpy(dtype="float64", copy=False)
    close_arr = pd.to_numeric(df["close"], errors="coerce").fillna(0.0).to_numpy(dtype="float64", copy=False)
    high_arr = pd.to_numeric(df["high"], errors="coerce").fillna(0.0).to_numpy(dtype="float64", copy=False)
    low_arr = pd.to_numeric(df["low"], errors="coerce").fillna(0.0).to_numpy(dtype="float64", copy=False)
    trade_date_arr = pd.to_datetime(df["trade_date"], errors="raise").dt.normalize().dt.strftime("%Y-%m-%d").to_numpy(copy=False)
    stock_code_arr = (
        df["stock_code"].astype(str).str.strip().to_numpy(copy=False)
        if "stock_code" in df.columns
        else None
    )
    stock_name_arr = (
        df["stock_name"].astype(str).str.strip().to_numpy(copy=False)
        if "stock_name" in df.columns
        else None
    )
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
        shift_t1_sell=bool(getattr(policy, "shift_t1_sell", False)),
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
        trade_date_arr=trade_date_arr,
        stock_code_arr=stock_code_arr,
        stock_name_arr=stock_name_arr,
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
        cost_enabled=cost_enabled,
        max_single_position_ratio=max_single_position_ratio,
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
    slot_fills_df = pd.DataFrame(sim.get("fill_events", []))
    if not slot_fills_df.empty:
        slot_fills_df = ensure_trade_date_normalized(slot_fills_df, col="trade_date")
    df.attrs["slot_fills_df"] = slot_fills_df
    slot_orders_df = pd.DataFrame(sim.get("order_events", []))
    if not slot_orders_df.empty:
        slot_orders_df = ensure_trade_date_normalized(slot_orders_df, col="trade_date")
    df.attrs["slot_orders_df"] = slot_orders_df

    if cost_enabled:
        pre_run = _simulate_cash_execution(
            open_arr=open_arr,
            high_arr=high_arr,
            low_arr=low_arr,
            close_arr=close_arr,
            vol_arr=vol_arr,
            trade_date_arr=trade_date_arr,
            stock_code_arr=stock_code_arr,
            stock_name_arr=stock_name_arr,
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
            cost_enabled=False,
            max_single_position_ratio=max_single_position_ratio,
            collect_arrays=False,
        )
        pre_nv = float(pre_run.get("final_equity", 0.0)) / init_cap if init_cap else np.nan
        df = _attach_cost_summary(
            df,
            buy_exec=buy_exec,
            sell_exec=sell_exec,
            pre_net_value=pre_nv,
        )
    return df


def add_position_and_returns_close_jit(
    df: pd.DataFrame,
    *,
    allow_intraday: bool = False,
    shift_t1_sell: bool = False,
    runtime: NetValueRuntime | None = None,
) -> pd.DataFrame:
    """
    add_position_and_returns_close 的 numba 版本（需要 numba）。
    """
    calc_position_returns_close_jit = _get_close_return_jit(runtime=runtime)
    if calc_position_returns_close_jit is None:
        raise ConfigurationError("numba not available")

    df = _prepare_trade_frame(df, date_col=COL_TRADE_DATE)

    direction = normalize_direction_series(df[SIGNAL_COL_DIRECTION])
    df[SIGNAL_COL_DIRECTION] = direction
    entry, exit_, allow_intraday = _build_entry_exit_from_direction(
        direction,
        buy_timing="next_open",
        sell_timing="signal_close",
        allow_intraday=allow_intraday,
        shift_t1_sell=shift_t1_sell,
    )
    entry = entry.astype(np.bool_, copy=False)
    exit_ = exit_.astype(np.bool_, copy=False)

    open_arr = pd.to_numeric(df["open"], errors="raise").to_numpy(dtype="float64", copy=False)
    close_arr = pd.to_numeric(df["close"], errors="raise").to_numpy(dtype="float64", copy=False)

    positions, buy_price, sell_price, daily_return, trade_return, net_value = calc_position_returns_close_jit(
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
    runtime: NetValueRuntime | None = None,
) -> pd.DataFrame:
    """
    根据配置选择 numba / 纯 Python 版本。
    """
    state_runtime = _NET_VALUE_RUNTIME if runtime is None else runtime
    if cfg is None:
        raise ConfigurationError("add_position_and_returns_close_auto 需要显式传入 cfg。")
    use_jit = _use_net_value_jit(cfg)
    if execution_policy is None:
        raise ConfigurationError("add_position_and_returns_close_auto 需要显式传入 execution_policy。")
    policy = execution_policy
    buy_timing = _normalize_buy_timing(policy)

    allow_intraday = bool(getattr(policy, "allow_intraday", False))
    if policy.sell_timing == "next_open":
        out = add_position_and_returns(df, execution_policy=policy, apply_costs=False, cfg=cfg)
        buy_exec, sell_exec = _infer_exec_flags_next_open(out)
        pre_nv = _safe_last_value(out["net_value"]) if "net_value" in out.columns else np.nan
        out = _apply_position_costs(
            out,
            buy_exec=buy_exec,
            sell_exec=sell_exec,
            cfg=cfg,
        )
        out = _attach_cost_summary(
            out,
            buy_exec=buy_exec,
            sell_exec=sell_exec,
            pre_net_value=pre_nv,
        )
        return out

    out: pd.DataFrame | None = None
    if use_jit and buy_timing == "next_open":
        try:
            out = add_position_and_returns_close_jit(
                df,
                allow_intraday=allow_intraday,
                shift_t1_sell=bool(getattr(policy, "shift_t1_sell", False)),
                runtime=state_runtime,
            )
        except Exception as e:
            state_runtime.warn_once(f"add_position_and_returns_close_jit 失败，已回退到纯 Python：{e}")
    elif use_jit and buy_timing != "next_open":
        state_runtime.warn_once("NET_VALUE_JIT=1 但 buy_timing=signal_close 尚未提供 JIT 版本，已回退到纯 Python。")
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
    out = _apply_position_costs(
        out,
        buy_exec=buy_exec,
        sell_exec=sell_exec,
        cfg=cfg,
    )
    out = _attach_cost_summary(
        out,
        buy_exec=buy_exec,
        sell_exec=sell_exec,
        pre_net_value=pre_nv,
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
    df = _prepare_trade_frame(df, date_col="trade_date")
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
        shift_t1_sell=bool(getattr(execution_policy, "shift_t1_sell", False)),
    )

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
        prefer_jit=_use_net_value_jit(cfg),
    )

    df["position"] = positions
    sell_exec_ser = pd.Series(sell_exec, index=df.index, dtype=bool)
    buy_exec_ser = pd.Series(buy_exec, index=df.index, dtype=bool)
    df["buy_price"] = _buy_exec_price_series(df, buy_exec=buy_exec, buy_timing=buy_timing)
    df["sell_price"] = df["close"].where(sell_exec_ser, np.nan)
    df["daily_return"] = daily_return
    df["net_value"] = _stable_net_value(daily_return)
    df["trade_return"] = _build_trade_return(
        df["buy_price"],
        df["sell_price"],
        sell_exec=sell_exec_ser,
    )

    if apply_costs:
        df = _apply_position_costs(
            df,
            buy_exec=buy_exec_ser,
            sell_exec=sell_exec_ser,
            cfg=cfg,
        )
    return df


__all__ = [
    "NetValueRuntime",
    "add_position_and_returns",
    "add_position_and_returns_cash",
    "add_position_and_returns_close",
    "add_position_and_returns_close_auto",
    "add_position_and_returns_close_jit",
    "create_net_value_runtime",
]
