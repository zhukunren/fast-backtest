"""Optional Windows AOT implementation of the stock-local rolling mean."""

from __future__ import annotations

import os
import sys
import sysconfig
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path

import numpy as np

from core.numerics.windows_kernel import windows_kernel_path

from .native_stock_aot import compatible_stock_ids, load_windows_stock_kernel

# Match the order of operations in native_rolling._build_numba_sum_stats.
# The incoming and outgoing observations have separate compensation terms.
STOCK_ROLLING_MEAN_SOURCE = r"""
#include <math.h>
#include <stdint.h>
#include <string.h>

__declspec(dllexport) int jshs_stock_rolling_mean_abi(void) {
    return 1;
}

__declspec(dllexport) void jshs_stock_rolling_mean(
    const double *values, const void *codes, int code_size, int64_t rows,
    int64_t window, int64_t min_periods, double *output
) {
    const uint64_t missing_bits = UINT64_C(0x7ff8000000000000);
    const int32_t *codes32 = (const int32_t *)codes;
    const int64_t *codes64 = (const int64_t *)codes;
    int64_t stock_start = 0;
    int64_t count = 0;
    int64_t negative_count = 0;
    int64_t consecutive = 0;
    double total = 0.0;
    double add_compensation = 0.0;
    double remove_compensation = 0.0;
    double previous = 0.0;

    for (int64_t row = 0; row < rows; ++row) {
        if (row > 0 && (code_size == sizeof(int32_t)
                ? codes32[row] != codes32[row - 1]
                : codes64[row] != codes64[row - 1])) {
            stock_start = row;
            count = 0;
            negative_count = 0;
            consecutive = 0;
            total = 0.0;
            add_compensation = 0.0;
            remove_compensation = 0.0;
        }

        const int64_t outgoing = row - window;
        if (outgoing >= stock_start && isfinite(values[outgoing])) {
            const double old = values[outgoing];
            const double y = -old - remove_compensation;
            const double updated = total + y;
            remove_compensation = (updated - total) - y;
            total = updated;
            --count;
            negative_count -= old < 0.0;
        }

        const double value = values[row];
        if (isfinite(value)) {
            const double y = value - add_compensation;
            const double updated = total + y;
            add_compensation = (updated - total) - y;
            total = updated;
            ++count;
            negative_count += value < 0.0;
            consecutive = consecutive > 0 && value == previous ? consecutive + 1 : 1;
            previous = value;
        }

        if (count < min_periods) {
            memcpy(output + row, &missing_bits, sizeof(double));
            continue;
        }
        double result = total / (double)count;
        if (consecutive >= count) {
            result = previous;
        } else if ((negative_count == 0 && result < 0.0) || (negative_count == count && result > 0.0)) {
            result = 0.0;
        }
        output[row] = result;
    }
}
"""


def windows_stock_rolling_mean_path() -> Path:
    return windows_kernel_path(STOCK_ROLLING_MEAN_SOURCE, "stock_rolling_mean.dll")


def load_windows_stock_rolling_mean(path: Path) -> Callable[..., None] | None:
    return load_windows_stock_kernel(path, "jshs_stock_rolling_mean", scalar_count=2)


@lru_cache(maxsize=1)
def _windows_kernel() -> Callable[..., None] | None:
    if sysconfig.get_platform() != "win-amd64":
        return None
    try:
        path = windows_stock_rolling_mean_path()
        return load_windows_stock_rolling_mean(path) if path.is_file() else None
    except OSError:
        return None


def try_windows_stock_rolling_mean(
    values: np.ndarray, stock_ids: np.ndarray, window: int, min_periods: int
) -> np.ndarray | None:
    if sys.platform != "win32" or os.environ.get("JSHS_STOCK_ROLLING_AOT") == "0":
        return None
    if not 1 <= min_periods <= window < (1 << 63):
        return None
    codes = compatible_stock_ids(values, stock_ids)
    if codes is None:
        return None
    kernel = _windows_kernel()
    if kernel is None:
        return None
    output = np.empty_like(values)
    kernel(values.ctypes.data, codes.ctypes.data, codes.itemsize, len(values), window, min_periods, output.ctypes.data)
    return output
