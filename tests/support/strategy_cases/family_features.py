"""Minimal grouped-window/index-alignment regression input."""

import pandas as pd


def compute_family_features(frame: pd.DataFrame, family: str) -> pd.DataFrame:
    if family != "post_burst_flag":
        raise ValueError("this fixture only covers the grouped range regression")
    ordered = frame.sort_values(["stock_code", "trade_date"], kind="mergesort")
    grouped = ordered.groupby("stock_code", sort=False)
    high = grouped["high"].rolling(5, min_periods=5).max().droplevel(0)
    low = grouped["low"].rolling(5, min_periods=5).min().droplevel(0)
    result = frame.copy()
    result["range_5"] = (high / low - 1.0).reindex(result.index)
    return result
