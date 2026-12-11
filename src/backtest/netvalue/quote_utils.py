"""Small quote helpers shared by legacy and cash net-value paths.

This module intentionally has no execution-engine imports.  Keeping quote
validation and valuation-mark construction here lets the legacy curve remain
lazy with respect to the optional cash execution engine.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from core.constants import COL_TRADE_DATE, FLOAT_TOLERANCE
from core.frames.invariants import ensure_trade_date_normalized
from core.numerics.array_ops import group_offsets


def is_valid_quote_price(value: object) -> bool:
    """Return whether a quote can be used for a fill or a mark."""
    try:
        price = float(value)
    except (TypeError, ValueError, OverflowError):
        return False
    return bool(np.isfinite(price) and price > FLOAT_TOLERANCE)


def advance_mark_price(last_mark: float, open_price: float, close_price: float) -> float:
    """Roll a single security's mark forward once."""
    if is_valid_quote_price(close_price):
        return float(close_price)
    if not is_valid_quote_price(last_mark) and is_valid_quote_price(open_price):
        return float(open_price)
    return last_mark


def _fill_numeric_mark_span(opens: np.ndarray, closes: np.ndarray, marks: np.ndarray) -> None:
    valid_close = np.isfinite(closes) & (closes > FLOAT_TOLERANCE)
    first_close = int(valid_close.argmax()) if valid_close.any() else len(closes)
    if first_close < len(closes):
        close_rows = np.arange(first_close, len(closes), dtype=np.intp)
        close_rows[~valid_close[first_close:]] = first_close
        np.maximum.accumulate(close_rows, out=close_rows)
        marks[first_close:] = closes[close_rows]
    if first_close:
        initial_opens = opens[:first_close]
        valid_open = np.isfinite(initial_opens) & (initial_opens > FLOAT_TOLERANCE)
        if valid_open.any():
            seed = int(valid_open.argmax())
            marks[seed:first_close] = initial_opens[seed]


def build_last_valid_mark_prices(
    open_arr: np.ndarray, close_arr: np.ndarray, *, stock_codes: np.ndarray | None = None
) -> np.ndarray:
    """Build end-of-row marks without turning invalid quotes into fills.

    A valid close advances the mark. Before the first valid close, a valid open
    can seed it so a valid open fill is not immediately valued at zero merely
    because that day's close is unavailable. A security change resets the mark;
    a different security's quote can never seed the new position's valuation.
    """
    if len(open_arr) != len(close_arr):
        raise ValueError("open_arr and close_arr must have the same length")
    if stock_codes is not None and len(stock_codes) != len(close_arr):
        raise ValueError("stock_codes and close_arr must have the same length")

    marks = np.full(len(close_arr), np.nan, dtype="float64")
    if all(
        isinstance(values, np.ndarray) and values.ndim == 1 and values.dtype.kind in "biuf" and values.itemsize <= 8
        for values in (open_arr, close_arr)
    ) and (stock_codes is None or isinstance(stock_codes, np.ndarray) and stock_codes.ndim == 1):
        opens = open_arr.astype(np.float64, copy=False)
        closes = close_arr.astype(np.float64, copy=False)
        offsets = (0, len(closes)) if stock_codes is None else group_offsets(stock_codes)
        for start, stop in zip(offsets[:-1], offsets[1:], strict=True):
            _fill_numeric_mark_span(opens[start:stop], closes[start:stop], marks[start:stop])
        return marks

    last_mark = np.nan
    owner = None
    for idx in range(len(close_arr)):
        if stock_codes is not None:
            code = stock_codes[idx]
            if code != owner:
                last_mark = np.nan
                owner = code
        last_mark = advance_mark_price(last_mark, open_arr[idx], close_arr[idx])
        marks[idx] = last_mark
    return marks


def prepare_trade_frame(df: pd.DataFrame, *, date_col: str = COL_TRADE_DATE) -> pd.DataFrame:
    """Normalize row order without truncating dates needed by pending orders."""
    out = df.copy()
    if date_col in out.columns:
        out = ensure_trade_date_normalized(out, col=date_col)
        if not out[date_col].is_monotonic_increasing:
            out = out.sort_values(date_col, kind="mergesort")
        if not isinstance(out.index, pd.RangeIndex):
            out = out.reset_index(drop=True)
        return out
    if not isinstance(out.index, pd.RangeIndex):
        return out.reset_index(drop=True)
    return out


def numeric_quote_array(df: pd.DataFrame, column: str) -> np.ndarray:
    return pd.to_numeric(df[column], errors="coerce").to_numpy(dtype="float64", copy=False)


def stock_code_array(df: pd.DataFrame) -> np.ndarray | None:
    if "stock_code" not in df.columns:
        return None
    return df["stock_code"].fillna("").astype(str).str.strip().to_numpy(copy=False)


__all__ = [
    "advance_mark_price",
    "build_last_valid_mark_prices",
    "is_valid_quote_price",
    "numeric_quote_array",
    "prepare_trade_frame",
    "stock_code_array",
]
