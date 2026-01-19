from __future__ import annotations

from typing import Tuple

import numpy as np
import pandas as pd


def prepare_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = df.columns.astype(str).str.lower()

    if "ts_code" in df.columns and "stock_code" not in df.columns:
        df = df.rename(columns={"ts_code": "stock_code"})
    if "vol" in df.columns and "volume" not in df.columns:
        df = df.rename(columns={"vol": "volume"})

    date_col = None
    for c in ("trade_date", "date", "datetime"):
        if c in df.columns:
            date_col = c
            break

    if date_col is not None:
        df[date_col] = pd.to_datetime(df[date_col], errors="raise").dt.normalize()
        df = df.sort_values(by=date_col, kind="mergesort").reset_index(drop=True)
        df["trade_date"] = df[date_col]
    else:
        df = df.sort_index(kind="mergesort").reset_index(drop=False)
        idx_col = df.columns[0]
        df["trade_date"] = pd.to_datetime(df[idx_col], errors="raise").dt.normalize()
        df = df.drop(columns=[idx_col])

    df = df.sort_values(by="trade_date", kind="mergesort").reset_index(drop=True)

    if df["trade_date"].duplicated(keep=False).any():
        sample = df.loc[df["trade_date"].duplicated(keep=False), "trade_date"].head(5).astype(str).tolist()
        raise ValueError(f"trade_date has duplicates: {sample}")

    required = ["open", "high", "low", "close", "volume", "stock_code"]
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(f"missing required columns: {missing}")

    for c in ("open", "high", "low", "close", "volume"):
        df[c] = pd.to_numeric(df[c], errors="raise")
        if df[c].isna().any():
            bad = df.loc[df[c].isna(), ["trade_date", "stock_code"]].head(5).to_dict(orient="records")
            raise ValueError(f"{c} contains NaN: {bad}")

    return df


def apply_trade_filter(buy_raw: np.ndarray, sell_raw: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """状态机，确保买卖操作交替进行。"""
    n = len(buy_raw)
    buy_trade = np.zeros(n, dtype=bool)
    sell_trade = np.zeros(n, dtype=bool)

    in_trade = False
    buy_pos = None

    for i in range(n):
        if not in_trade:
            if buy_raw[i] and i < n - 1:
                buy_trade[i] = True
                in_trade = True
                buy_pos = i
            continue

        if buy_pos is None:
            in_trade = False
            continue

        if sell_raw[i] and (i < n - 1) and (i > buy_pos):
            sell_trade[i] = True
            in_trade = False
            buy_pos = None
            continue

    return buy_trade, sell_trade


def rsi(series: pd.Series, n: int) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.rolling(n, min_periods=n).mean()
    avg_loss = loss.rolling(n, min_periods=n).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    return 100 - (100 / (1 + rs))
