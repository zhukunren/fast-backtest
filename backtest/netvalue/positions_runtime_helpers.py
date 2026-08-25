"""Execution timing, quote normalization, and JIT runtime helpers."""
from __future__ import annotations

import numpy as np
import pandas as pd

from core.constants import COL_TRADE_DATE, DIRECTION_BUY, DIRECTION_SELL
from core.logging import log_warn
from core.invariants import ensure_trade_date_normalized
from core.returns_calculator import defer_entry_day_signal_close_exits
from .close_jit import compile_close_return_jit
from .quote_utils import is_valid_quote_price


class NetValueRuntime:
    """Own net-value JIT warning and compiled-function state for one scope."""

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
    return NetValueRuntime()


def reset_net_value_jit_warning() -> None:
    _NET_VALUE_RUNTIME.reset_jit_warning()


def _use_net_value_jit(cfg=None) -> bool:
    performance = getattr(cfg, "performance", None)
    return bool(getattr(performance, "net_value_jit", False))


def _compile_close_return_jit():
    return compile_close_return_jit()


def _get_close_return_jit(*, runtime: NetValueRuntime | None = None):
    state_runtime = _NET_VALUE_RUNTIME if runtime is None else runtime
    return state_runtime.get_close_return_jit()


def _stable_net_value(daily_returns: pd.Series | np.ndarray) -> np.ndarray:
    growth = np.asarray(1.0 + np.asarray(daily_returns, dtype="float64"), dtype=np.longdouble)
    return np.cumprod(growth, dtype=np.longdouble).astype("float64")


def _numeric_quote_array(df: pd.DataFrame, column: str) -> np.ndarray:
    return pd.to_numeric(df[column], errors="coerce").to_numpy(dtype="float64", copy=False)


def _filter_invalid_execution_prices(
    entry: np.ndarray,
    exit_: np.ndarray,
    *,
    open_arr: np.ndarray,
    close_arr: np.ndarray,
    buy_timing: str,
    sell_timing: str,
    allow_intraday: bool,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    entry_arr = np.asarray(entry, dtype=bool)
    exit_arr = np.asarray(exit_, dtype=bool)
    if entry_arr.shape != exit_arr.shape:
        raise ValueError(f"entry/exit shape mismatch: {entry_arr.shape} vs {exit_arr.shape}")
    if len(entry_arr) != len(open_arr) or len(entry_arr) != len(close_arr):
        raise ValueError("entry/exit and quote arrays must have the same length")
    buy_prices = close_arr if str(buy_timing).strip().lower() == "signal_close" else open_arr
    default_sell_price_type = "open" if str(sell_timing).strip().lower() == "next_open" else "close"
    buy_valid = np.asarray([is_valid_quote_price(value) for value in buy_prices], dtype=bool)
    effective_entry = np.zeros(len(entry_arr), dtype=bool)
    effective_exit = np.zeros(len(exit_arr), dtype=bool)
    exit_price_type = np.full(len(exit_arr), "", dtype=object)
    held = False
    pending_exit = False
    pending_exit_price_type = default_sell_price_type
    for idx in range(len(entry_arr)):
        was_held = held
        buy_now = (not was_held) and bool(entry_arr[idx]) and bool(buy_valid[idx])
        effective_entry[idx] = buy_now
        explicit_exit_requested = bool(exit_arr[idx])
        exit_requested = explicit_exit_requested or pending_exit
        terminal_fresh_exit = idx == len(entry_arr) - 1 and buy_now and bool(exit_arr[idx]) and not allow_intraday
        can_sell = was_held or (buy_now and allow_intraday) or terminal_fresh_exit
        sell_now = False
        if can_sell and exit_requested:
            price_type = pending_exit_price_type if pending_exit else default_sell_price_type
            sell_price = open_arr[idx] if price_type == "open" else close_arr[idx]
            if is_valid_quote_price(sell_price):
                sell_now = True
                effective_exit[idx] = True
                exit_price_type[idx] = price_type
                pending_exit = False
            else:
                pending_exit = True
                pending_exit_price_type = "open"
        elif buy_now and exit_requested:
            pending_exit = True
            pending_exit_price_type = "open"
        if was_held:
            held = not sell_now
        elif buy_now:
            held = not sell_now
    return effective_entry, effective_exit, exit_price_type


def _apply_pending_open_exit_returns(
    daily_return: np.ndarray,
    *,
    sell_exec: np.ndarray,
    exit_price_types: np.ndarray,
    open_arr: np.ndarray,
    mark_close_arr: np.ndarray,
) -> np.ndarray:
    out = np.asarray(daily_return, dtype="float64").copy()
    for idx in np.flatnonzero(np.asarray(sell_exec, dtype=bool) & (np.asarray(exit_price_types, dtype=object) == "open")):
        if idx <= 0:
            out[idx] = 0.0
            continue
        previous_mark = mark_close_arr[idx - 1]
        open_price = open_arr[idx]
        if is_valid_quote_price(previous_mark) and is_valid_quote_price(open_price):
            out[idx] = float(open_price) / float(previous_mark) - 1.0
        else:
            out[idx] = 0.0
    return out


def _prepare_trade_frame(df: pd.DataFrame, *, date_col: str = COL_TRADE_DATE) -> pd.DataFrame:
    out = df.copy()
    if date_col in out.columns:
        out = ensure_trade_date_normalized(out, col=date_col)
        if not out[date_col].is_monotonic_increasing:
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
    price_valid = pd.to_numeric(df["open"], errors="coerce").notna() | pd.to_numeric(df["close"], errors="coerce").notna()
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
        entry = direction.eq(DIRECTION_BUY).fillna(False).to_numpy(dtype=bool, copy=True)
    else:
        entry = direction.shift(1).eq(DIRECTION_BUY).fillna(False).to_numpy(dtype=bool, copy=True)
    if str(sell_timing).lower() == "next_open":
        exit_ = direction.shift(1).eq(DIRECTION_SELL).fillna(False).to_numpy(dtype=bool, copy=True)
        allow_intraday = False
    else:
        exit_ = direction.eq(DIRECTION_SELL).fillna(False).to_numpy(dtype=bool, copy=True)
        exit_ = defer_entry_day_signal_close_exits(entry, exit_, allow_intraday=allow_intraday, shift_t1_sell=shift_t1_sell)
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
    prices = pd.to_numeric(df[price_col], errors="coerce")
    return prices.where(buy_exec_ser, np.nan)


__all__ = [
    "NetValueRuntime",
    "_NET_VALUE_RUNTIME",
    "_apply_pending_open_exit_returns",
    "_build_entry_exit_from_direction",
    "_buy_exec_price_series",
    "_clip_trailing_price_nan_rows",
    "_compile_close_return_jit",
    "_filter_invalid_execution_prices",
    "_get_close_return_jit",
    "_normalize_buy_timing",
    "_numeric_quote_array",
    "_prepare_trade_frame",
    "_stable_net_value",
    "_use_net_value_jit",
    "create_net_value_runtime",
    "reset_net_value_jit_warning",
]
