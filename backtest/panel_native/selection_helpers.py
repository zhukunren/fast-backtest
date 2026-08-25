"""Shared timing and aligned-array helpers for panel selection."""
from __future__ import annotations

import numpy as np
import pandas as pd

from core.exceptions import DataValidationError
from core.timing_flags import coerce_timing_flag_series


def readonly(values: np.ndarray, *, dtype: np.dtype | None = None) -> np.ndarray:
    array = np.asarray(values, dtype=dtype)
    if not array.flags.c_contiguous:
        array = np.ascontiguousarray(array)
    array.setflags(write=False)
    return array


def normalized_timestamp(value: object | None) -> np.datetime64 | None:
    if value is None:
        return None
    return np.datetime64(pd.Timestamp(value).normalize(), "ns")


def buy_timing(execution_policy) -> str:
    if execution_policy is None:
        raise DataValidationError("execution_policy is required for signal finalization")
    timing = str(getattr(execution_policy, "buy_timing", "") or "next_open").strip().casefold()
    if timing not in {"next_open", "signal_close"}:
        raise DataValidationError(f"unsupported buy_timing={timing!r}")
    return timing


def coerce_aligned_flag(values: np.ndarray, *, name: str, row_count: int) -> np.ndarray:
    series = pd.Series(values, copy=False)
    if len(series) != row_count:
        raise DataValidationError(f"{name} length does not match panel ({len(series)} vs {row_count})")
    return coerce_timing_flag_series(series, column_name=name, error_cls=DataValidationError).to_numpy(dtype=bool, copy=False)


__all__ = ["buy_timing", "coerce_aligned_flag", "normalized_timestamp", "readonly"]
