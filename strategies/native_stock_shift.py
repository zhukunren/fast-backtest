"""Optional Windows AOT implementation of the stock-local shift primitive."""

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

# Keep the small C source alongside its ABI so a normal Python installation
# can reproduce the optional DLL with the project build tool.
STOCK_SHIFT_SOURCE = r"""
#include <stdint.h>
#include <string.h>

__declspec(dllexport) int jshs_stock_shift_abi(void) {
    return 1;
}

__declspec(dllexport) void jshs_stock_shift(
    const double *values, const void *codes, int code_size, int64_t rows,
    int64_t periods, double *output
) {
    const uint64_t missing_bits = UINT64_C(0x7ff8000000000000);
    for (int64_t row = 0; row < rows; ++row) {
        if (periods >= 0 && row >= periods) {
            const int64_t source = row - periods;
            const int same_stock = code_size == sizeof(int32_t)
                ? ((const int32_t *)codes)[source] == ((const int32_t *)codes)[row]
                : ((const int64_t *)codes)[source] == ((const int64_t *)codes)[row];
            if (same_stock) {
                memcpy(output + row, values + source, sizeof(double));
                continue;
            }
        }
        memcpy(output + row, &missing_bits, sizeof(double));
    }
}
"""


def windows_stock_shift_path() -> Path:
    return windows_kernel_path(STOCK_SHIFT_SOURCE, "stock_shift.dll")


def load_windows_stock_shift(path: Path) -> Callable[..., None] | None:
    return load_windows_stock_kernel(path, "jshs_stock_shift", scalar_count=1)


@lru_cache(maxsize=1)
def _windows_kernel() -> Callable[..., None] | None:
    if sysconfig.get_platform() != "win-amd64":
        return None
    try:
        path = windows_stock_shift_path()
        return load_windows_stock_shift(path) if path.is_file() else None
    except OSError:
        return None


def try_windows_stock_shift(values: np.ndarray, stock_ids: np.ndarray, periods: int) -> np.ndarray | None:
    if sys.platform != "win32" or os.environ.get("JSHS_STOCK_SHIFT_AOT") == "0":
        return None
    if not -(1 << 63) <= periods < (1 << 63):
        return None
    codes = compatible_stock_ids(values, stock_ids)
    if codes is None:
        return None
    kernel = _windows_kernel()
    if kernel is None:
        return None
    output = np.empty_like(values)
    kernel(values.ctypes.data, codes.ctypes.data, codes.itemsize, len(values), periods, output.ctypes.data)
    return output
