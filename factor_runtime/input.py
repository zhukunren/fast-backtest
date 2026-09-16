"""Input normalization helpers for the factor evaluation CLI."""
from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pandas as pd


def normalize_trade_dates(values: pd.Series) -> pd.Series:
    dates = pd.to_datetime(values.astype("string").str.strip(), errors="raise", format="mixed").dt.normalize()
    if dates.isna().any():
        raise ValueError("trade dates cannot be missing")
    return dates


def read_factor_panel(path: Path) -> pd.DataFrame:
    if path.suffix.casefold() == ".parquet":
        frame = pd.read_parquet(path)
    elif path.suffix.casefold() == ".csv":
        frame = pd.read_csv(path, dtype={"stock_code": "string", "trade_date": "string"})
    else:
        raise ValueError("factor panel must be CSV or Parquet")
    missing = sorted({"trade_date", "stock_code"} - set(frame.columns), key=str.casefold)
    if missing:
        raise ValueError(f"panel is missing columns: {missing}")
    if frame.empty:
        raise ValueError("factor panel cannot be empty")
    frame = frame.copy()
    frame["trade_date"] = normalize_trade_dates(frame["trade_date"])
    codes = frame["stock_code"].astype("string").str.strip().str.upper()
    if codes.isna().any() or codes.eq("").any():
        raise ValueError("stock_code cannot be missing or empty")
    frame["stock_code"] = codes
    if frame.duplicated(["stock_code", "trade_date"]).any():
        raise ValueError("factor panel contains duplicate stock/date keys")
    for column in ("open", "high", "low", "close", "volume", "amount"):
        if column not in frame:
            continue
        values = pd.to_numeric(frame[column], errors="raise").to_numpy(dtype=float, na_value=np.nan)
        if np.isinf(values).any() or (values < 0).any():
            raise ValueError(f"panel {column} must contain non-negative finite values or missing quotes")
        if column in {"open", "high", "low", "close"} and (values == 0).any():
            raise ValueError(f"panel {column} prices must be positive")
        frame[column] = values
    for lower, upper in (("low", "high"), ("low", "open"), ("low", "close"), ("open", "high"), ("close", "high")):
        if lower in frame and upper in frame and (frame[lower] > frame[upper]).any():
            raise ValueError(f"panel OHLC invariant violated: {lower} > {upper}")
    return frame.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)


def read_factor_calendar(path: Path) -> list[pd.Timestamp]:
    if path.suffix.casefold() == ".csv":
        frame = pd.read_csv(path, dtype="string")
    elif path.suffix.casefold() == ".parquet":
        frame = pd.read_parquet(path)
    else:
        raise ValueError("factor calendar must be CSV or Parquet")
    date_column = next((name for name in ("cal_date", "trade_date", "date", "calendar_date") if name in frame), None)
    if date_column is None and len(frame.columns) == 1:
        date_column = frame.columns[0]
    if date_column is None:
        raise ValueError("calendar requires a cal_date or trade_date column")
    if "is_open" in frame:
        frame = frame.loc[availability_masks_from_frame(frame, ("is_open",))["is_open"]]
    dates = normalize_trade_dates(frame[date_column]).drop_duplicates().sort_values()
    if dates.empty:
        raise ValueError("calendar contains no trading dates")
    return dates.tolist()


def availability_masks_from_frame(frame: pd.DataFrame, fields: Sequence[str]) -> dict[str, np.ndarray]:
    """Convert declared availability columns into strict row-aligned masks."""
    masks: dict[str, np.ndarray] = {}
    for field in fields:
        if field not in frame.columns:
            raise ValueError(f"availability field is missing from panel: {field}")
        series = frame[field]
        if pd.api.types.is_bool_dtype(series):
            masks[field] = series.fillna(False).to_numpy(dtype=bool)
            continue
        text = series.astype("string").str.strip().str.casefold()
        recognized = text.map({
            "true": True,
            "yes": True,
            "y": True,
            "1": True,
            "false": False,
            "no": False,
            "n": False,
            "0": False,
        })
        if bool(recognized.notna().all()):
            masks[field] = recognized.to_numpy(dtype=bool)
            continue
        numeric = pd.to_numeric(series, errors="coerce")
        if bool(numeric.notna().all()) and bool(numeric.isin([0, 1]).all()):
            masks[field] = numeric.to_numpy(dtype=bool)
            continue
        raise ValueError(f"availability field must contain boolean or 0/1 values: {field}")
    return masks


__all__ = ["availability_masks_from_frame", "normalize_trade_dates", "read_factor_calendar", "read_factor_panel"]
