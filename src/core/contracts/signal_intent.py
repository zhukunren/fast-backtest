"""Canonical raw-intent conversion shared by trusted and isolated authors."""

from __future__ import annotations

import numpy as np
import pandas as pd

from core.constants import (
    DIRECTION_BUY,
    DIRECTION_NONE,
    DIRECTION_SELL,
    SIGNAL_COL_BUY,
    SIGNAL_COL_BUY_RAW,
    SIGNAL_COL_DIRECTION,
    SIGNAL_COL_SELL,
    SIGNAL_COL_SELL_RAW,
)


def _coerce_signal_value(value: object, *, column_name: str, error_cls: type[Exception]) -> bool:
    if value is None or value is pd.NA or value is pd.NaT:
        return False
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, np.integer)) and value in (0, 1):
        return bool(value)
    if isinstance(value, (float, np.floating)):
        if np.isnan(value):
            return False
        if np.isfinite(value) and value in (0.0, 1.0):
            return bool(value)
    raise error_cls(f"{column_name} must contain only boolean-compatible values (bool, 0/1, or null)")


def coerce_signal_bool_array(
    series: pd.Series | np.ndarray,
    *,
    column_name: str,
    expected_index: pd.Index | None = None,
    copy: bool = False,
    error_cls: type[Exception] = ValueError,
) -> np.ndarray:
    """Convert a signal Series without treating arbitrary values as true."""
    if isinstance(series, np.ndarray):
        if series.ndim != 1 or (expected_index is not None and len(series) != len(expected_index)):
            raise error_cls(f"{column_name} must be a one-dimensional array aligned to the strategy DataFrame")
        series = pd.Series(series, index=expected_index, copy=False)
    if not isinstance(series, pd.Series):
        raise error_cls(f"{column_name} must be a pandas Series or numpy array")
    if expected_index is not None and not series.index.equals(expected_index):
        raise error_cls(f"{column_name} index must exactly match the strategy DataFrame index")
    if pd.api.types.is_bool_dtype(series.dtype):
        return series.fillna(False).to_numpy(dtype=bool, copy=copy)

    values = [
        _coerce_signal_value(value, column_name=column_name, error_cls=error_cls)
        for value in series.to_numpy(copy=False)
    ]
    array = np.asarray(values, dtype=bool)
    return array.copy() if copy else array


def finalize_signals(df: pd.DataFrame, buy_cond: pd.Series, sell_cond: pd.Series) -> pd.DataFrame:
    """Write raw strategy intent; tradability and execution remain engine-owned."""
    buy_raw = coerce_signal_bool_array(buy_cond, column_name="buy_cond", expected_index=df.index)
    sell_raw = coerce_signal_bool_array(sell_cond, column_name="sell_cond", expected_index=df.index)

    df[SIGNAL_COL_BUY_RAW] = buy_raw
    df[SIGNAL_COL_SELL_RAW] = sell_raw
    df[SIGNAL_COL_BUY] = buy_raw
    df[SIGNAL_COL_SELL] = sell_raw
    direction = np.full(len(df), DIRECTION_NONE, dtype=object)
    direction[buy_raw] = DIRECTION_BUY
    direction[sell_raw] = DIRECTION_SELL
    df[SIGNAL_COL_DIRECTION] = direction
    return df


__all__ = ["coerce_signal_bool_array", "finalize_signals"]
