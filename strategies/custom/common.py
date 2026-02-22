"""
Common utilities for custom strategies.
"""
from __future__ import annotations

from typing import Tuple

import numpy as np
import pandas as pd
from core.constants import (
    SIGNAL_COL_BUY_RAW, SIGNAL_COL_SELL_RAW, SIGNAL_COL_BUY, SIGNAL_COL_SELL, SIGNAL_COL_DIRECTION,
    DIRECTION_BUY, DIRECTION_SELL, DIRECTION_NONE,
    RISK_COL_NEXT_UP_LIMIT_OK,
    LIMIT_UP_PERCENT_MAIN,
    LIMIT_UP_PERCENT_CYTECH,
    LIMIT_UP_PERCENT_BEIJING,
    LIMIT_UP_PERCENT_ST,
)


def prepare_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize and validate OHLCV data."""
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
    """
    Filter buy/sell signals to ensure proper trade sequencing.
    - Only execute buy signal if not currently in a trade
    - Only execute sell signal if in a trade and after buy signal
    """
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


def finalize_signals(
    df: pd.DataFrame,
    buy_cond: pd.Series,
    sell_cond: pd.Series,
) -> pd.DataFrame:
    """
    最终化信号，添加涨停板保护并生成标准信号列。

    逻辑与 strategies.builtin.common.finalize_signals 保持一致：
    - 根据股票板块推断涨停幅度（主板 9.8%，创业/科创 19.8%，北交所 29.8%，ST 4.9%）
    - 计算次日开盘相对前收涨幅；若触及涨停，则过滤买入信号（无法成交）
    - 输出列：buy_signal_raw/sell_signal_raw/buy_signal/sell_signal/direction/next_up_limit_ok
    """
    buy_cond = pd.Series(buy_cond, index=df.index).fillna(False)
    sell_cond = pd.Series(sell_cond, index=df.index).fillna(False)

    next_open = df["open"].shift(-1)
    prev_close = df["close"].replace(0, np.nan)
    next_open_chg_pct = (next_open / prev_close - 1.0) * 100.0

    code_series = df["stock_code"].astype(str)
    if len(code_series) > 0 and code_series.nunique(dropna=False) == 1:
        code_val = code_series.iloc[0].strip().upper()
        code_no_suffix = code_val.split(".")[0]
        is_bj = code_val.endswith(".BJ") or code_no_suffix.startswith("BJ")
        is_kc = code_no_suffix.startswith("688") or code_no_suffix.startswith("689")
        is_cy = code_no_suffix.startswith("300") or code_no_suffix.startswith("301")
        is_st = code_no_suffix.startswith("ST") or code_no_suffix.startswith("*ST")

        limit_pct_val = LIMIT_UP_PERCENT_MAIN
        if is_kc or is_cy:
            limit_pct_val = LIMIT_UP_PERCENT_CYTECH
        if is_bj:
            limit_pct_val = LIMIT_UP_PERCENT_BEIJING
        if is_st and not (is_kc or is_cy or is_bj):
            limit_pct_val = LIMIT_UP_PERCENT_ST
        limit_pct = pd.Series(limit_pct_val, index=df.index, dtype="float64")
    else:
        code = code_series.str.upper().str.strip()
        code_no_suffix = code.str.split(".").str[0]
        is_bj = code.str.endswith(".BJ") | code_no_suffix.str.startswith("BJ")
        is_kc = code_no_suffix.str.startswith("688") | code_no_suffix.str.startswith("689")
        is_cy = code_no_suffix.str.startswith("300") | code_no_suffix.str.startswith("301")
        is_st = code_no_suffix.str.match(r"^\*?ST")

        limit_pct = pd.Series(LIMIT_UP_PERCENT_MAIN, index=df.index)
        limit_pct = limit_pct.mask(is_kc | is_cy, LIMIT_UP_PERCENT_CYTECH)
        limit_pct = limit_pct.mask(is_bj, LIMIT_UP_PERCENT_BEIJING)
        limit_pct = limit_pct.mask(is_st & ~(is_kc | is_cy | is_bj), LIMIT_UP_PERCENT_ST)

    df[RISK_COL_NEXT_UP_LIMIT_OK] = next_open_chg_pct < limit_pct
    buy_cond = buy_cond & df[RISK_COL_NEXT_UP_LIMIT_OK].fillna(False)

    df[SIGNAL_COL_BUY_RAW] = buy_cond.astype(bool)
    df[SIGNAL_COL_SELL_RAW] = sell_cond.astype(bool)
    df[SIGNAL_COL_BUY] = df[SIGNAL_COL_BUY_RAW].copy()
    df[SIGNAL_COL_SELL] = df[SIGNAL_COL_SELL_RAW].copy()
    df[SIGNAL_COL_DIRECTION] = np.select(
        [df[SIGNAL_COL_SELL], df[SIGNAL_COL_BUY]],
        [DIRECTION_SELL, DIRECTION_BUY],
        default=DIRECTION_NONE,
    )

    return df
