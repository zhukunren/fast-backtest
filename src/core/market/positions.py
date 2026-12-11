"""Optional Windows kernel for the existing single-series returns calculation."""

from __future__ import annotations

import os
import sys
import sysconfig
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path

import numpy as np

from core.numerics.windows_kernel import load_windows_kernel, windows_kernel_path

POSITIONS_AND_RETURNS_SOURCE = r"""
#include <stdint.h>

__declspec(dllexport) int jshs_positions_and_returns_abi(void) {
    return 1;
}

__declspec(dllexport) void jshs_positions_and_returns(
    const double *open_prices, const double *close_prices,
    const uint8_t *entries, const uint8_t *exits, int64_t rows,
    int allow_intraday, int buy_at_close, int sell_at_open,
    int64_t *positions, uint8_t *buys, uint8_t *sells, double *daily_returns
) {
    int previous_position = 0;
    for (int64_t row = 0; row < rows; ++row) {
        const int entry = entries[row] != 0;
        const int exit = exits[row] != 0;
        const int buy = !previous_position && entry;
        buys[row] = buy;
        sells[row] = exit && (previous_position || (allow_intraday && buy));

        int position = previous_position;
        if (buy) {
            position = !(allow_intraday && exit);
        } else if (previous_position && exit) {
            position = 0;
        }
        positions[row] = position;

        double daily_return = 0.0;
        if (previous_position) {
            const double previous_close = close_prices[row - 1];
            if (previous_close != 0.0) {
                const double price = exit && sell_at_open ? open_prices[row] : close_prices[row];
                daily_return = price / previous_close - 1.0;
            }
        } else if (buy && !buy_at_close && open_prices[row] != 0.0) {
            daily_return = close_prices[row] / open_prices[row] - 1.0;
        }
        daily_returns[row] = daily_return;
        previous_position = position;
    }
}
"""

_PRICE = np.dtype(np.float64)
_FLAG = np.dtype(bool)


def windows_positions_and_returns_path() -> Path:
    return windows_kernel_path(POSITIONS_AND_RETURNS_SOURCE, "positions_and_returns.dll")


def load_windows_positions_and_returns(path: Path) -> Callable[..., None] | None:
    import ctypes

    pointer = ctypes.c_void_p
    int_flag = ctypes.c_int
    return load_windows_kernel(
        path,
        "jshs_positions_and_returns",
        (
            pointer,
            pointer,
            pointer,
            pointer,
            ctypes.c_int64,
            int_flag,
            int_flag,
            int_flag,
            pointer,
            pointer,
            pointer,
            pointer,
        ),
    )


@lru_cache(maxsize=1)
def _windows_kernel() -> Callable[..., None] | None:
    if sysconfig.get_platform() != "win-amd64":
        return None
    try:
        path = windows_positions_and_returns_path()
        return load_windows_positions_and_returns(path) if path.is_file() else None
    except OSError:
        return None


def try_windows_positions_and_returns(
    open_arr: np.ndarray,
    close_arr: np.ndarray,
    entry: np.ndarray,
    exit_: np.ndarray,
    *,
    allow_intraday: bool,
    buy_at_close: bool,
    sell_at_open: bool,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray] | None:
    if sys.platform != "win32" or os.environ.get("JSHS_POSITIONS_RETURNS_AOT") == "0":
        return None
    kernel = _windows_kernel()
    if kernel is None:
        return None
    inputs = (open_arr, close_arr, entry, exit_)
    for values, dtype in zip(inputs, (_PRICE, _PRICE, _FLAG, _FLAG), strict=True):
        if (
            not isinstance(values, np.ndarray)
            or values.ndim != 1
            or values.shape != open_arr.shape
            or values.dtype != dtype
            or not values.flags.c_contiguous
            or not values.flags.aligned
        ):
            return None
    count = len(open_arr)
    positions = np.empty(count, dtype=np.int64)
    buys = np.empty(count, dtype=bool)
    sells = np.empty(count, dtype=bool)
    daily_returns = np.empty(count, dtype=np.float64)
    kernel(
        open_arr.ctypes.data,
        close_arr.ctypes.data,
        entry.ctypes.data,
        exit_.ctypes.data,
        count,
        allow_intraday,
        buy_at_close,
        sell_at_open,
        positions.ctypes.data,
        buys.ctypes.data,
        sells.ctypes.data,
        daily_returns.ctypes.data,
    )
    return positions, buys, sells, daily_returns
