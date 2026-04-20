from __future__ import annotations

from typing import Any, Mapping

import numpy as np
import pandas as pd

from ._indicators import (
    atr,
    cci,
    ema,
    hold_exit,
    lower_shadow_ratio,
    mfi,
    rolling_zscore,
    rsi,
    safe_div,
    sma,
    stochastic,
    to_float,
    volume_ratio,
)


def rsi_reclaim_reversal(df: pd.DataFrame, p: Mapping[str, Any]) -> tuple[pd.Series, pd.Series, pd.Series]:
    close = to_float(df["close"])
    rsi_value = rsi(close, p["rsi"])
    ema_short = ema(close, p["ema_window"])
    lower_shadow = lower_shadow_ratio(df)
    reclaim = (rsi_value > float(p["rsi_floor"])) & (rsi_value.shift(1) <= float(p["rsi_floor"]))
    buy = reclaim & (lower_shadow > float(p["shadow_min"])) & (close > to_float(df["open"])) & (close > ema_short)
    sell = hold_exit(buy, p["hold_days"]) | (rsi_value > float(p["rsi_ceiling"])) | (close < ema_short) | (close.pct_change(3) < -float(p["stop_loss"]))
    score = (-rsi_value / 100.0).clip(-1.0, 0.0) + lower_shadow.clip(0.0, 1.0) + close.pct_change(3).clip(-0.2, 0.2)
    return buy, sell, score


def stochastic_reversal(df: pd.DataFrame, p: Mapping[str, Any]) -> tuple[pd.Series, pd.Series, pd.Series]:
    close = to_float(df["close"])
    k, d = stochastic(df["high"], df["low"], close, p["k_window"], p["d_window"])
    cross_up = (k > d) & (k.shift(1) <= d.shift(1))
    buy = cross_up & (k < float(p["entry_k"])) & (close > close.shift(1))
    sell = hold_exit(buy, p["hold_days"]) | ((k < d) & (k > float(p["exit_k"]))) | (close.pct_change(3) < -float(p["stop_loss"]))
    score = ((float(p["entry_k"]) - k) / 100.0).clip(-1.0, 1.0) + close.pct_change(3).clip(-0.2, 0.2)
    return buy, sell, score


def mfi_rebound(df: pd.DataFrame, p: Mapping[str, Any]) -> tuple[pd.Series, pd.Series, pd.Series]:
    close = to_float(df["close"])
    mfi_value = mfi(df["high"], df["low"], close, df["volume"], p["mfi_window"])
    ema_short = ema(close, p["ema_window"])
    lower_shadow = lower_shadow_ratio(df)
    buy = (
        (mfi_value < float(p["mfi_entry"]))
        & (mfi_value > mfi_value.shift(1))
        & (lower_shadow > float(p["shadow_min"]))
        & (close > ema_short)
    )
    sell = hold_exit(buy, p["hold_days"]) | (mfi_value > float(p["mfi_exit"])) | (close < ema_short)
    score = ((float(p["mfi_entry"]) - mfi_value) / 100.0).clip(-1.0, 1.0) + lower_shadow.clip(0.0, 1.0)
    return buy, sell, score


def cci_reversal(df: pd.DataFrame, p: Mapping[str, Any]) -> tuple[pd.Series, pd.Series, pd.Series]:
    close = to_float(df["close"])
    cci_value = cci(df["high"], df["low"], close, p["cci_window"])
    ema_short = ema(close, p["ema_window"])
    cross = (cci_value > float(p["cci_entry"])) & (cci_value.shift(1) <= float(p["cci_entry"]))
    buy = cross & (close > to_float(df["open"])) & (close > ema_short)
    sell = hold_exit(buy, p["hold_days"]) | (cci_value > float(p["cci_exit"])) | (close < ema_short) | (close.pct_change(3) < -float(p["stop_loss"]))
    score = (-cci_value / 200.0).clip(-2.0, 2.0) + close.pct_change(3).clip(-0.2, 0.2)
    return buy, sell, score


def bollinger_mean_revert(df: pd.DataFrame, p: Mapping[str, Any]) -> tuple[pd.Series, pd.Series, pd.Series]:
    close = to_float(df["close"])
    window = int(p["bb_window"])
    mid = sma(close, window)
    std = close.rolling(window, min_periods=window).std()
    z = (close - mid) / std.replace(0.0, np.nan)
    bb_width = (2.0 * std) / mid.replace(0.0, np.nan)
    ema_short = ema(close, p["ema_window"])
    buy = (z < float(p["z_entry"])) & (close > to_float(df["open"])) & (close > close.shift(1)) & (bb_width < float(p["width_cap"])) & (close > ema_short)
    sell = hold_exit(buy, p["hold_days"]) | (z > float(p["z_exit"])) | (close > mid)
    score = (-z).clip(-1.0, 3.0) - bb_width.clip(0.0, 0.5)
    return buy, sell, score


def zscore_mean_revert(df: pd.DataFrame, p: Mapping[str, Any]) -> tuple[pd.Series, pd.Series, pd.Series]:
    close = to_float(df["close"])
    z = rolling_zscore(close, p["mean_window"])
    ema_short = ema(close, p["ema_window"])
    buy = (z < float(p["z_entry"])) & (close > close.shift(1)) & (close > ema_short)
    sell = hold_exit(buy, p["hold_days"]) | (z > float(p["z_exit"])) | (close.pct_change(3) < -float(p["stop_loss"]))
    score = (-z).clip(-1.0, 3.0) + close.pct_change(3).clip(-0.2, 0.2)
    return buy, sell, score


def keltner_reclaim(df: pd.DataFrame, p: Mapping[str, Any]) -> tuple[pd.Series, pd.Series, pd.Series]:
    close = to_float(df["close"])
    basis = ema(close, p["kc_window"])
    atr_value = atr(df["high"], df["low"], close, p["kc_window"])
    lower = basis - float(p["atr_mult"]) * atr_value
    vol = volume_ratio(df["volume"], max(10, int(p["kc_window"]) // 2))
    reclaim = (close > lower) & (close.shift(1) <= lower.shift(1))
    buy = reclaim & (close > to_float(df["open"])) & (vol > float(p["volume_min"])) & (close > ema(close, p["ema_window"]))
    sell = hold_exit(buy, p["hold_days"]) | (close > basis) | (close < lower) | (close.pct_change(3) < -float(p["stop_loss"]))
    score = (safe_div(close, lower) - 1.0).clip(-0.3, 0.3) + 0.25 * (vol - 1.0).clip(-1.0, 3.0)
    return buy, sell, score


def support_bounce(df: pd.DataFrame, p: Mapping[str, Any]) -> tuple[pd.Series, pd.Series, pd.Series]:
    close = to_float(df["close"])
    support = to_float(df["low"]).rolling(int(p["support_window"]), min_periods=int(p["support_window"])).min().shift(1)
    proximity = safe_div(close, support) - 1.0
    lower_shadow = lower_shadow_ratio(df)
    vol = volume_ratio(df["volume"], max(10, int(p["support_window"]) // 2))
    buy = (
        proximity.between(0.0, float(p["support_band"]))
        & (lower_shadow > float(p["shadow_min"]))
        & (close > to_float(df["open"]))
        & (vol > float(p["volume_min"]))
    )
    ret5 = close.pct_change(5)
    sell = (
        hold_exit(buy, p["hold_days"])
        | (close < support * (1.0 - float(p["stop_loss"])))
        | (ret5 > float(p["take_profit"]))
    )
    score = (-proximity.abs()).clip(-0.2, 0.0) + lower_shadow.clip(0.0, 1.0) + 0.25 * (vol - 1.0).clip(-1.0, 3.0)
    return buy, sell, score


REVERSAL_FAMILIES = {
    "rsi_reclaim_reversal": rsi_reclaim_reversal,
    "stochastic_reversal": stochastic_reversal,
    "mfi_rebound": mfi_rebound,
    "cci_reversal": cci_reversal,
    "bollinger_mean_revert": bollinger_mean_revert,
    "zscore_mean_revert": zscore_mean_revert,
    "keltner_reclaim": keltner_reclaim,
    "support_bounce": support_bounce,
}
