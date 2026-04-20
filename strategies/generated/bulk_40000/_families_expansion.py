from __future__ import annotations

from typing import Any, Mapping

import numpy as np
import pandas as pd

from ._indicators import atr, close_location, ema, hold_exit, safe_div, sma, to_float, volume_ratio


def atr_expansion_breakout(df: pd.DataFrame, p: Mapping[str, Any]) -> tuple[pd.Series, pd.Series, pd.Series]:
    close = to_float(df["close"])
    atr_value = atr(df["high"], df["low"], close, p["atr_window"])
    atr_pct = safe_div(atr_value, close)
    atr_mean = atr_pct.rolling(int(p["trend_window"]), min_periods=int(p["trend_window"])).mean()
    high_roll = to_float(df["high"]).rolling(int(p["breakout_window"]), min_periods=int(p["breakout_window"])).max().shift(1)
    vol = volume_ratio(df["volume"], max(10, int(p["breakout_window"]) // 2))
    expansion = atr_pct > atr_mean * float(p["expansion_mult"])
    buy = expansion & (close > high_roll) & (vol > float(p["volume_min"]))
    sell = hold_exit(buy, p["hold_days"]) | (close < ema(close, p["trend_window"])) | (close.pct_change(3) < -float(p["stop_loss"]))
    score = (atr_pct - atr_mean).clip(-0.1, 0.2) + (safe_div(close, high_roll) - 1.0).clip(-0.1, 0.2) + 0.25 * (vol - 1.0).clip(-1.0, 3.0)
    return buy, sell, score


def squeeze_breakout(df: pd.DataFrame, p: Mapping[str, Any]) -> tuple[pd.Series, pd.Series, pd.Series]:
    close = to_float(df["close"])
    window = int(p["squeeze_window"])
    mid = sma(close, window)
    std = close.rolling(window, min_periods=window).std()
    bb_upper = mid + 2.0 * std
    bb_lower = mid - 2.0 * std
    atr_value = atr(df["high"], df["low"], close, window)
    basis = ema(close, p["ema_window"])
    kc_upper = basis + float(p["atr_mult"]) * atr_value
    kc_lower = basis - float(p["atr_mult"]) * atr_value
    squeeze_on = (bb_upper < kc_upper) & (bb_lower > kc_lower)
    vol = volume_ratio(df["volume"], max(10, window // 2))
    trigger = squeeze_on.shift(1).fillna(False) & (~squeeze_on.fillna(False))
    buy = trigger & (close > bb_upper) & (vol > float(p["volume_min"]))
    sell = hold_exit(buy, p["hold_days"]) | (close < basis) | (close.pct_change(3) < -float(p["stop_loss"]))
    score = (-((bb_upper - bb_lower) / mid.replace(0.0, np.nan))).clip(-0.5, 0.5) + close.pct_change(5).clip(-0.2, 0.3)
    return buy, sell, score


def inside_bar_breakout(df: pd.DataFrame, p: Mapping[str, Any]) -> tuple[pd.Series, pd.Series, pd.Series]:
    high = to_float(df["high"])
    low = to_float(df["low"])
    close = to_float(df["close"])
    inside_prev = (high.shift(1) < high.shift(2)) & (low.shift(1) > low.shift(2))
    vol = volume_ratio(df["volume"], max(10, int(p["ema_window"])))
    breakout_level = high.shift(1) * (1.0 + float(p["breakout_buffer"]))
    buy = inside_prev & (close > breakout_level) & (close_location(df) > float(p["close_loc_min"])) & (vol > float(p["volume_min"])) & (close > ema(close, p["ema_window"]))
    sell = hold_exit(buy, p["hold_days"]) | (close < low.shift(1)) | (close.pct_change(3) < -float(p["stop_loss"]))
    score = (safe_div(close, breakout_level) - 1.0).clip(-0.2, 0.2) + close_location(df).clip(0.0, 1.0)
    return buy, sell, score


def range_expansion_follow(df: pd.DataFrame, p: Mapping[str, Any]) -> tuple[pd.Series, pd.Series, pd.Series]:
    close = to_float(df["close"])
    daily_range = safe_div(to_float(df["high"]) - to_float(df["low"]), close.shift(1))
    range_avg = daily_range.rolling(int(p["range_window"]), min_periods=int(p["range_window"])).mean()
    range_ratio = daily_range / range_avg.replace(0.0, np.nan)
    close_loc = close_location(df)
    vol = volume_ratio(df["volume"], max(10, int(p["range_window"])))
    ret20 = close.pct_change(20)
    buy = (
        (range_ratio > float(p["range_ratio_min"]))
        & (close_loc > float(p["close_loc_min"]))
        & (ret20 > float(p["momentum_min"]))
        & (vol > float(p["volume_min"]))
    )
    sell = hold_exit(buy, p["hold_days"]) | (close_loc < float(p["close_loc_exit"]))
    score = range_ratio.clip(0.0, 4.0) + close_loc.clip(0.0, 1.0) + ret20.clip(-0.2, 0.4)
    return buy, sell, score


EXPANSION_FAMILIES = {
    "atr_expansion_breakout": atr_expansion_breakout,
    "squeeze_breakout": squeeze_breakout,
    "inside_bar_breakout": inside_bar_breakout,
    "range_expansion_follow": range_expansion_follow,
}
