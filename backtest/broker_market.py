"""
Helpers for row/price lookup from normalized daily price frames.
"""
from __future__ import annotations

from typing import Optional

import pandas as pd

from core.constants import COL_TRADE_DATE


def get_row(price_df: pd.DataFrame, date: pd.Timestamp) -> Optional[pd.Series]:
    temp = price_df[price_df[COL_TRADE_DATE] == date]
    if temp.empty:
        return None
    return temp.iloc[0]


def get_price(price_df: pd.DataFrame, date: pd.Timestamp, field: str) -> Optional[float]:
    row = get_row(price_df, date)
    if row is None or field not in row:
        return None
    val = row[field]
    try:
        return float(val)
    except Exception:
        return None


def get_prev_close(price_df: pd.DataFrame, date: pd.Timestamp) -> Optional[float]:
    if COL_TRADE_DATE not in price_df.columns:
        return None
    idx_list = price_df.index[price_df[COL_TRADE_DATE] == date].tolist()
    if not idx_list:
        return None
    idx = idx_list[0]
    if idx <= 0:
        return None
    try:
        return float(price_df.iloc[idx - 1]["close"])
    except Exception:
        return None


__all__ = [
    "get_prev_close",
    "get_price",
    "get_row",
]
