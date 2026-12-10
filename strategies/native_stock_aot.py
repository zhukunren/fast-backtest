"""Shared buffer and DLL contracts for the Windows stock-local kernels."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import numpy as np

from core.numerics.windows_kernel import load_windows_kernel


def load_windows_stock_kernel(path: Path, symbol: str, scalar_count: int) -> Callable[..., None] | None:
    """Load a versioned buffer kernel with signed 64-bit scalar parameters."""
    import ctypes

    return load_windows_kernel(
        path,
        symbol,
        (
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_int64,
            *([ctypes.c_int64] * scalar_count),
            ctypes.c_void_p,
        ),
    )


def compatible_stock_ids(values: np.ndarray, stock_ids: np.ndarray) -> np.ndarray | None:
    """Return a view of a compatible native-endian ID buffer."""
    if not isinstance(stock_ids, np.ndarray):
        return None
    codes = np.asarray(stock_ids)
    if (
        values.ndim != 1
        or codes.shape != values.shape
        or values.dtype != np.dtype(np.float64)
        or codes.dtype not in (np.dtype(np.int32), np.dtype(np.int64))
        or not values.flags.c_contiguous
        or not codes.flags.c_contiguous
        or not values.flags.aligned
        or not codes.flags.aligned
    ):
        return None
    return codes
