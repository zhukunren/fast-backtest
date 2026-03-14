from __future__ import annotations

import numpy as np


def compute_positions(
    entry: np.ndarray,
    exit_: np.ndarray,
    *,
    allow_intraday: bool,
) -> np.ndarray:
    n = len(entry)
    positions = np.zeros(n, dtype=int)
    prev = 0
    for i in range(n):
        e = bool(entry[i])
        x = bool(exit_[i])
        if prev == 0 and e:
            if x and (not allow_intraday):
                curr = 1
            else:
                curr = 0 if x else 1
        elif prev == 1 and x:
            curr = 0
        else:
            curr = prev
        positions[i] = curr
        prev = curr
    return positions


def compute_exec_flags(
    entry: np.ndarray,
    exit_: np.ndarray,
    positions: np.ndarray,
    *,
    allow_intraday: bool,
) -> tuple[np.ndarray, np.ndarray]:
    prev_pos = np.roll(positions, 1)
    if len(prev_pos) > 0:
        prev_pos[0] = 0
    buy_exec = (prev_pos == 0) & entry
    if allow_intraday:
        sell_exec = ((prev_pos == 1) & exit_) | ((prev_pos == 0) & entry & exit_)
    else:
        sell_exec = (prev_pos == 1) & exit_
    return buy_exec, sell_exec


def compute_daily_returns(
    open_arr: np.ndarray,
    close_arr: np.ndarray,
    entry: np.ndarray,
    exit_: np.ndarray,
    positions: np.ndarray,
    *,
    allow_intraday: bool,
    buy_timing: str,
    sell_timing: str,
) -> np.ndarray:
    n = len(open_arr)
    prev_close = np.roll(close_arr, 1)
    if n > 0:
        prev_close[0] = 0.0

    oc_return = np.zeros(n, dtype="float64")
    oc_mask = open_arr != 0
    if oc_mask.any():
        oc_return[oc_mask] = close_arr[oc_mask] / open_arr[oc_mask] - 1.0

    cc_return = np.zeros(n, dtype="float64")
    cc_mask = prev_close != 0
    if cc_mask.any():
        cc_return[cc_mask] = close_arr[cc_mask] / prev_close[cc_mask] - 1.0
    if n > 0:
        cc_return[0] = 0.0

    prev_pos = np.roll(positions, 1)
    if n > 0:
        prev_pos[0] = 0

    buy_timing = str(buy_timing).strip().lower() or "next_open"
    if allow_intraday:
        mask_intraday = (prev_pos == 0) & entry & exit_
        mask_open_only = (prev_pos == 0) & entry & (~exit_)
    else:
        mask_intraday = np.zeros(n, dtype=bool)
        mask_open_only = (prev_pos == 0) & entry
    mask_hold = (prev_pos == 1) & (~exit_)
    mask_close = (prev_pos == 1) & exit_

    daily_returns = np.zeros(n, dtype="float64")
    if buy_timing == "signal_close":
        daily_returns[mask_open_only | mask_intraday] = 0.0
    else:
        daily_returns[mask_open_only | mask_intraday] = oc_return[mask_open_only | mask_intraday]
    if str(sell_timing).lower() == "next_open":
        daily_returns[mask_hold] = cc_return[mask_hold]
        oc_prev = np.zeros(n, dtype="float64")
        if cc_mask.any():
            oc_prev[cc_mask] = open_arr[cc_mask] / prev_close[cc_mask] - 1.0
        daily_returns[mask_close] = oc_prev[mask_close]
    else:
        daily_returns[mask_hold | mask_close] = cc_return[mask_hold | mask_close]

    return daily_returns


def compute_positions_and_returns(
    open_arr: np.ndarray,
    close_arr: np.ndarray,
    entry: np.ndarray,
    exit_: np.ndarray,
    *,
    allow_intraday: bool,
    buy_timing: str,
    sell_timing: str,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    positions = compute_positions(entry, exit_, allow_intraday=allow_intraday)
    buy_exec, sell_exec = compute_exec_flags(entry, exit_, positions, allow_intraday=allow_intraday)
    daily_returns = compute_daily_returns(
        open_arr,
        close_arr,
        entry,
        exit_,
        positions,
        allow_intraday=allow_intraday,
        buy_timing=buy_timing,
        sell_timing=sell_timing,
    )
    return positions, buy_exec, sell_exec, daily_returns

