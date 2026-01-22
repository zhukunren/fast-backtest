from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.strategy_utils import (
    apply_trade_state_machine,
    normalize_columns,
    parse_trade_date,
    validate_no_duplicate_dates,
    validate_required_columns,
)


def preprocess_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df = normalize_columns(df)
    df = parse_trade_date(df)
    df = df.sort_values(by="trade_date", kind="mergesort").reset_index(drop=True)
    validate_no_duplicate_dates(df)
    validate_required_columns(df)
    return df


def calc_rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.rolling(period, min_periods=period).mean()
    avg_loss = loss.rolling(period, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))
    return rsi


def finalize_signals(
    df: pd.DataFrame,
    buy_cond: pd.Series,
    sell_cond: pd.Series,
) -> pd.DataFrame:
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

        limit_pct_val = 9.8
        if is_kc or is_cy:
            limit_pct_val = 19.8
        if is_bj:
            limit_pct_val = 29.8
        if is_st and not (is_kc or is_cy or is_bj):
            limit_pct_val = 4.9
        limit_pct = pd.Series(limit_pct_val, index=df.index, dtype="float64")
    else:
        code = code_series.str.upper().str.strip()
        code_no_suffix = code.str.split(".").str[0]
        is_bj = code.str.endswith(".BJ") | code_no_suffix.str.startswith("BJ")
        is_kc = code_no_suffix.str.startswith("688") | code_no_suffix.str.startswith("689")
        is_cy = code_no_suffix.str.startswith("300") | code_no_suffix.str.startswith("301")
        is_st = code_no_suffix.str.match(r"^\\*?ST")

        limit_pct = pd.Series(9.8, index=df.index)
        limit_pct = limit_pct.mask(is_kc | is_cy, 19.8)
        limit_pct = limit_pct.mask(is_bj, 29.8)
        limit_pct = limit_pct.mask(is_st & ~(is_kc | is_cy | is_bj), 4.9)

    df["next_up_limit_ok"] = next_open_chg_pct < limit_pct
    buy_cond = buy_cond & df["next_up_limit_ok"].fillna(False)

    df["BUY_SIGNAL"] = buy_cond.astype(bool)
    df["SELL_SIGNAL"] = sell_cond.astype(bool)

    df["BUY_SIGNAL_RAW"] = df["BUY_SIGNAL"].copy()
    df["SELL_SIGNAL_RAW"] = df["SELL_SIGNAL"].copy()

    buy_raw = df["BUY_SIGNAL_RAW"].fillna(False).to_numpy(dtype=bool)
    sell_raw = df["SELL_SIGNAL_RAW"].fillna(False).to_numpy(dtype=bool)

    trade_dates = df["trade_date"].dt.strftime("%Y-%m-%d").to_numpy()
    code_val = str(df["stock_code"].iloc[0]) if "stock_code" in df.columns and len(df) > 0 else ""
    buy_trade, sell_trade = apply_trade_state_machine(
        buy_raw,
        sell_raw,
        trade_dates=trade_dates,
        stock_code=code_val,
        print_on_shift=True,
    )

    df["BUY_SIGNAL"] = buy_trade
    df["SELL_SIGNAL"] = sell_trade

    df["direction"] = np.select(
        [df["SELL_SIGNAL"], df["BUY_SIGNAL"]],
        ["sell", "buy"],
        default="",
    )

    return df
