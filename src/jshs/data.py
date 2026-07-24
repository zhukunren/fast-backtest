"""Data loading helpers for the public API."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd

from .errors import DataError

REQUIRED_PRICE_COLUMNS = ("trade_date", "stock_code", "open", "high", "low", "close", "volume")
NUMERIC_PRICE_COLUMNS = ("open", "high", "low", "close", "volume")
OHLC_COLUMNS = ("open", "high", "low", "close")


def load_prices(data: str | Path | pd.DataFrame) -> pd.DataFrame:
    """Load and normalize daily OHLCV price data.

    ``data`` may be a CSV path or an existing DataFrame. The returned frame is
    sorted by ``trade_date`` and ``stock_code`` and uses pandas timestamps for
    ``trade_date``.
    """

    if isinstance(data, pd.DataFrame):
        frame = data.copy()
    elif isinstance(data, (str, Path)):
        frame = pd.read_csv(Path(data))
    else:
        raise DataError("data must be a CSV path or pandas DataFrame")
    _require_columns(frame.columns, REQUIRED_PRICE_COLUMNS)
    if frame.empty:
        raise DataError("price data must contain at least one row")

    failures: list[str] = []
    frame["trade_date"] = _parse_trade_dates(frame["trade_date"])
    stock_code = frame["stock_code"]
    if stock_code.isna().any() or stock_code.astype(str).str.strip().eq("").any():
        failures.append("price data contains empty stock_code values")
    frame["stock_code"] = stock_code.astype(str).str.strip()
    for column in NUMERIC_PRICE_COLUMNS:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")

    if frame["trade_date"].isna().any():
        failures.append("price data contains invalid trade_date values")
    if frame[list(REQUIRED_PRICE_COLUMNS)].isna().any().any():
        failures.append("price data contains nulls after normalization")
    if frame.duplicated(["trade_date", "stock_code"]).any():
        failures.append("price data contains duplicate trade_date/stock_code rows")

    numeric = frame[list(NUMERIC_PRICE_COLUMNS)]
    numeric_complete = not numeric.isna().any().any()
    numeric_finite = numeric_complete and bool(np.isfinite(numeric.to_numpy(dtype=float)).all())
    if numeric_complete and not numeric_finite:
        failures.append("price data contains non-finite OHLCV values")
    if numeric_finite:
        if (frame[list(OHLC_COLUMNS)] <= 0).any().any():
            failures.append("price data contains non-positive OHLC prices")
        if (frame["volume"] < 0).any():
            failures.append("price data contains negative volume")
        high_too_low = frame["high"] < frame[list(OHLC_COLUMNS)].max(axis=1)
        low_too_high = frame["low"] > frame[list(OHLC_COLUMNS)].min(axis=1)
        if (high_too_low | low_too_high).any():
            failures.append("price data contains inconsistent OHLC values")

    if failures:
        raise DataError("; ".join(dict.fromkeys(failures)))
    return frame.sort_values(["trade_date", "stock_code"], kind="mergesort").reset_index(drop=True)


def _require_columns(actual: Iterable[str], required: Iterable[str]) -> None:
    missing = [column for column in required if column not in actual]
    if missing:
        raise DataError(f"missing required price columns: {missing}")


def _parse_trade_dates(values: pd.Series) -> pd.Series:
    text = values.astype("string").str.strip()
    is_yyyymmdd = text.str.fullmatch(r"\d{8}").fillna(False)
    parsed = pd.Series(pd.NaT, index=values.index, dtype="datetime64[ns]")
    if is_yyyymmdd.any():
        parsed.loc[is_yyyymmdd] = pd.to_datetime(text.loc[is_yyyymmdd], errors="coerce", format="%Y%m%d")
    if (~is_yyyymmdd).any():
        parsed.loc[~is_yyyymmdd] = pd.to_datetime(text.loc[~is_yyyymmdd], errors="coerce", format="mixed")
    return parsed
