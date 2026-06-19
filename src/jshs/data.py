"""Data loading helpers for the public API."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

import pandas as pd

from .errors import DataError

REQUIRED_PRICE_COLUMNS = ("trade_date", "stock_code", "open", "high", "low", "close", "volume")


def load_prices(data: str | Path | pd.DataFrame) -> pd.DataFrame:
    """Load and normalize daily OHLCV price data.

    ``data`` may be a CSV path or an existing DataFrame. The returned frame is
    sorted by ``trade_date`` and ``stock_code`` and uses pandas timestamps for
    ``trade_date``.
    """

    if isinstance(data, pd.DataFrame):
        frame = data.copy()
    else:
        frame = pd.read_csv(Path(data))
    _require_columns(frame.columns, REQUIRED_PRICE_COLUMNS)
    frame["trade_date"] = pd.to_datetime(frame["trade_date"])
    frame["stock_code"] = frame["stock_code"].astype(str)
    for column in ("open", "high", "low", "close", "volume"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    if frame[list(REQUIRED_PRICE_COLUMNS)].isna().any().any():
        raise DataError("price data contains nulls after normalization")
    return frame.sort_values(["trade_date", "stock_code"], kind="mergesort").reset_index(drop=True)


def _require_columns(actual: Iterable[str], required: Iterable[str]) -> None:
    missing = [column for column in required if column not in actual]
    if missing:
        raise DataError(f"missing required price columns: {missing}")
