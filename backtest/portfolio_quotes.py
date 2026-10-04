"""Shared phase-price and constraint quote projection for weight execution."""

from __future__ import annotations

import numpy as np
import pandas as pd

from .panel_native import QuoteStore


def price_map_for_date(
    quotes: QuoteStore, *, codes: tuple[str, ...], date: pd.Timestamp, column: str
) -> dict[str, float]:
    if column not in quotes.columns:
        return {}
    values = quotes.column(column)
    out: dict[str, float] = {}
    for code in codes:
        row = quotes.position(code, date)
        if row < 0:
            continue
        try:
            price = float(values[row])
        except (TypeError, ValueError):
            continue
        if np.isfinite(price) and price > 0:
            out[code] = price
    return out


def _quote_value(quotes: QuoteStore, column: str, row: int) -> float | None:
    if column not in quotes.columns:
        return None
    try:
        value = float(quotes.column(column)[row])
    except (TypeError, ValueError, OverflowError):
        return None
    return value if np.isfinite(value) else None


def _positive_quote_value(quotes: QuoteStore, column: str, row: int) -> float | None:
    value = _quote_value(quotes, column, row)
    return value if value is not None and value > 0 else None


def quote_bar_for_date(quotes: QuoteStore, *, code: str, date: pd.Timestamp) -> dict | None:
    row = quotes.position(code, date)
    if row < 0:
        return None
    stock_slice = quotes.stock_slice(code)
    previous_close = _positive_quote_value(quotes, "pre_close", row)
    if previous_close is None and row > int(stock_slice.start or 0):
        previous_close = _positive_quote_value(quotes, "close", row - 1)
    stock_name = None
    if "stock_name" in quotes.columns:
        raw_name = quotes.column("stock_name")[row]
        stock_name = str(raw_name).strip() if raw_name is not None else None
    return {
        "open": _quote_value(quotes, "open", row),
        "high": _quote_value(quotes, "high", row),
        "low": _quote_value(quotes, "low", row),
        "close": _quote_value(quotes, "close", row),
        "volume": _quote_value(quotes, "volume", row),
        "previous_close": previous_close,
        "stock_name": stock_name,
    }
