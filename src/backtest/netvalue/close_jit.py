"""Optional Numba implementation for close-timing position returns."""

from __future__ import annotations

import numpy as np


def _close_position(prev_pos, entry, exit_, index, length, allow_intraday):
    terminal_flat = (index == length - 1) and (prev_pos == 0) and entry and exit_ and (not allow_intraday)
    current = prev_pos
    if prev_pos == 0 and entry:
        if exit_ and not allow_intraday:
            current = 0 if terminal_flat else 1
        else:
            current = 0 if exit_ else 1
    elif prev_pos == 1 and exit_:
        current = 0
    return current, terminal_flat


def _close_sell_execution(prev_pos, entry, exit_, allow_intraday, terminal_flat):
    if allow_intraday:
        return ((prev_pos == 1) and exit_) or ((prev_pos == 0) and entry and exit_)
    return ((prev_pos == 1) and exit_) or terminal_flat


def _close_daily_return(prev_pos, buy_exec, index, open_arr, close_arr):
    daily = 0.0
    if buy_exec:
        if open_arr[index] != 0:
            daily = close_arr[index] / open_arr[index] - 1.0
    elif prev_pos == 1 and index > 0:
        if close_arr[index - 1] != 0:
            daily = close_arr[index] / close_arr[index - 1] - 1.0
    return daily


def _close_trade_return(sell_exec, last_entry, sell_price):
    if not sell_exec:
        return np.nan
    if not np.isnan(last_entry) and last_entry != 0:
        return sell_price / last_entry - 1.0
    return 0.0


def compile_close_return_jit(disk_cache: bool = True):
    try:
        from numba import njit
    except Exception:
        return None
    close_position = njit(inline="always")(_close_position)
    close_sell_execution = njit(inline="always")(_close_sell_execution)
    close_daily_return = njit(inline="always")(_close_daily_return)
    close_trade_return = njit(inline="always")(_close_trade_return)

    @njit(cache=disk_cache)
    def _compiled_with_helpers(open_arr, close_arr, entry_arr, exit_arr, allow_intraday):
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
            entry = entry_arr[i]
            exit_ = exit_arr[i]
            current, terminal_flat = close_position(prev_pos, entry, exit_, i, n, allow_intraday)
            positions[i] = current
            buy_exec = (prev_pos == 0) and entry
            sell_exec = close_sell_execution(prev_pos, entry, exit_, allow_intraday, terminal_flat)
            if buy_exec:
                buy_price[i] = open_arr[i]
                last_entry = open_arr[i]
            if sell_exec:
                sell_price[i] = close_arr[i]
            daily = close_daily_return(prev_pos, buy_exec, i, open_arr, close_arr)
            daily_return[i] = daily
            net = net * (1.0 + daily)
            net_value[i] = net
            trade_return[i] = close_trade_return(sell_exec, last_entry, sell_price[i])
            prev_pos = current
        return positions, buy_price, sell_price, daily_return, trade_return, net_value

    return _compiled_with_helpers


__all__ = ["compile_close_return_jit"]
