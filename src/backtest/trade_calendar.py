"""
Trade-calendar normalization and clipping helpers.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Set
from numbers import Number

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from core.constants import COL_TRADE_DATE
from core.exceptions import DataValidationError


def normalize_trade_days(
    days: Iterable[object] | pd.DataFrame | None, *, name: str = "trade_days"
) -> list[pd.Timestamp]:
    return normalize_trade_days_index(days, name=name).to_list()


def normalize_trade_days_index(
    days: Iterable[object] | pd.DataFrame | None, *, name: str = "trade_days"
) -> pd.DatetimeIndex:
    """Normalize valid daily labels, retaining the existing sort/dedup policy."""
    return _coerce_trade_days_index(days, name=name, allow_frame=True).unique().sort_values()


def _coerce_trade_days_index(days: object, *, name: str, allow_frame: bool = False) -> pd.DatetimeIndex:
    """Validate date values before applying any caller-specific ordering policy."""
    if days is None:
        raise DataValidationError(f"{name} must be explicitly supplied from the configured trade calendar.")
    if isinstance(days, pd.DataFrame) and allow_frame:
        if COL_TRADE_DATE in days.columns:
            days = days[COL_TRADE_DATE]
        elif "cal_date" in days.columns:
            days = days["cal_date"]
        else:
            raise DataValidationError(f"{name} DataFrame 缺少 trade_date/cal_date 列。")
    if isinstance(days, (str, bytes, Mapping, Set, pd.DataFrame)) or not isinstance(days, Iterable):
        raise DataValidationError(f"{name} must be an ordered sequence of dates.")
    if isinstance(days, pd.DatetimeIndex):
        idx = days
    else:
        raw_days = list(days)
        if any(isinstance(day, Number) for day in raw_days):
            raise DataValidationError(f"{name} must contain date labels, not numeric epoch values.")
        try:
            idx = pd.DatetimeIndex(pd.to_datetime(raw_days, errors="raise", format="mixed"))
        except (TypeError, ValueError, OverflowError) as exc:
            raise DataValidationError(f"{name} must contain valid dates.") from exc
    if idx.empty:
        raise DataValidationError(f"{name} must be non-empty.")
    if idx.tz is not None:
        raise DataValidationError(f"{name} must use timezone-naive trading dates.")
    if idx.hasnans:
        raise DataValidationError(f"{name} contains an empty date.")
    try:
        # Normalize in a wider unit so midnight below Timestamp.min cannot
        # wrap into a different century before the final range check.
        return idx.as_unit("us").normalize().as_unit("ns").rename(None)
    except (TypeError, ValueError, OverflowError) as exc:
        raise DataValidationError(f"{name} must contain valid dates within nanosecond range.") from exc


def normalize_trade_date_bound(value: object, *, name: str = "date") -> pd.Timestamp | None:
    """Resolve an optional window/schedule bound using the calendar date contract."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    return _coerce_trade_days_index((value,), name=name)[0]


def validate_explicit_trade_days(
    trade_days: object,
    *,
    start_date: str | pd.Timestamp | None = None,
    end_date: str | pd.Timestamp | None = None,
    name: str = "trade_days",
) -> pd.DatetimeIndex:
    """Validate an execution axis without repairing order, duplicates or bounds."""
    idx = _coerce_trade_days_index(trade_days, name=name)
    if not idx.is_monotonic_increasing:
        raise DataValidationError(f"{name} must be sorted in ascending order.")
    if idx.has_duplicates:
        raise DataValidationError(f"{name} must not contain duplicate dates.")
    start = normalize_trade_date_bound(start_date, name=f"{name}.start_date")
    end = normalize_trade_date_bound(end_date, name=f"{name}.end_date")
    if start is not None and end is not None and start > end:
        raise DataValidationError(f"{name} has an invalid requested window: start_date > end_date.")
    outside: NDArray[np.bool_] = np.zeros(len(idx), dtype=bool)
    if start is not None:
        outside |= idx < start
    if end is not None:
        outside |= idx > end
    if bool(outside.any()):
        sample = idx[outside][:5].strftime("%Y-%m-%d").tolist()
        raise DataValidationError(f"{name} contains dates outside the requested window: {sample}")
    return idx


def extract_frame_date_range(
    df: pd.DataFrame | None, *, date_col: str = COL_TRADE_DATE, name: str = "signal_df"
) -> tuple[pd.Timestamp, pd.Timestamp] | None:
    if df is None or df.empty:
        return None
    if date_col not in df.columns:
        raise DataValidationError(f"{name} 缺少 {date_col} 列。")
    idx = normalize_trade_days_index(df[date_col], name=f"{name}.{date_col}")
    return idx[0], idx[-1]


def clip_trade_days_to_range(
    days: list[pd.Timestamp], *, start: pd.Timestamp, end: pd.Timestamp, name: str = "trade_days"
) -> list[pd.Timestamp]:
    start, end = _coerce_trade_days_index((start, end), name=f"{name}.bounds")
    if start > end:
        raise DataValidationError(f"{name} has an invalid requested window: start > end.")
    idx = _coerce_trade_days_index(days, name=name)
    clipped = idx[(idx >= start) & (idx <= end)].to_list()
    if not clipped:
        raise DataValidationError(
            f"{name} 按日期范围裁剪后为空：range={start.strftime('%Y-%m-%d')}~{end.strftime('%Y-%m-%d')}"
        )
    return clipped


__all__ = [
    "clip_trade_days_to_range",
    "extract_frame_date_range",
    "normalize_trade_date_bound",
    "normalize_trade_days",
    "normalize_trade_days_index",
    "validate_explicit_trade_days",
]
