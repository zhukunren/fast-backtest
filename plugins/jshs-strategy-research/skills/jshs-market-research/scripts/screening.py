"""A worked price/volume screen for an already selected daily price panel."""

from __future__ import annotations

import math

import pandas as pd


def volume_breakouts(
    bars: pd.DataFrame, as_of: str, *, price_days: int, volume_days: int, volume_multiple: float
) -> pd.DataFrame:
    """Close strictly above preceding highs, volume at least a multiple of its preceding mean."""
    if min(price_days, volume_days) < 1 or not math.isfinite(volume_multiple) or volume_multiple <= 0:
        raise ValueError("lookbacks and volume multiple must be positive")
    frame = bars.loc[:, ["stock_code", "trade_date", "high", "close", "volume"]].copy()
    date = pd.Timestamp(str(as_of)).normalize()
    frame["trade_date"] = pd.to_datetime(frame["trade_date"].astype(str), format="mixed").dt.normalize()
    frame = frame.loc[frame["trade_date"] <= date].sort_values(["stock_code", "trade_date"])
    if frame.duplicated(["stock_code", "trade_date"]).any():
        raise ValueError("duplicate stock_code/trade_date in the price window")
    for column in ("high", "close", "volume"):
        frame[column] = pd.to_numeric(frame[column], errors="raise")
    stocks = frame.groupby("stock_code", sort=False)
    frame["prior_high"] = stocks["high"].transform(lambda values: values.shift().rolling(price_days).max())
    frame["prior_mean_volume"] = stocks["volume"].transform(lambda values: values.shift().rolling(volume_days).mean())
    frame["volume_ratio"] = frame["volume"].div(frame["prior_mean_volume"].where(frame["prior_mean_volume"] > 0))
    selected = (
        (frame["trade_date"] == date)
        & (frame["close"] > frame["prior_high"])
        & (frame["volume_ratio"] >= volume_multiple)
    )
    return frame.loc[selected].sort_values(["volume_ratio", "stock_code"], ascending=[False, True])
