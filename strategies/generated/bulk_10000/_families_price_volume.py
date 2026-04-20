from __future__ import annotations

from typing import Any, Mapping

import pandas as pd

from ._indicators import (
    body_ratio,
    close_location,
    ema,
    hold_exit,
    macd,
    obv,
    rolling_vwap,
    safe_div,
    to_float,
    upper_shadow_ratio,
    volume_ratio,
)


def volume_thrust(df: pd.DataFrame, p: Mapping[str, Any]) -> tuple[pd.Series, pd.Series, pd.Series]:
    close = to_float(df["close"])
    ret1 = close.pct_change(1)
    ret3 = close.pct_change(3)
    ret2 = close.pct_change(2)
    vol = volume_ratio(df["volume"], max(10, int(p["ema_window"])))
    ema_mid = ema(close, p["ema_window"])
    buy = (ret1 > float(p["thrust_min"])) & (vol > float(p["volume_min"])) & (close > ema_mid) & (ret3 > 0.0)
    sell = hold_exit(buy, p["hold_days"]) | (ret2 < -float(p["stop_loss"])) | (vol < float(p["vol_exit"]))
    score = 2.0 * ret1.clip(-0.1, 0.2) + 0.40 * (vol - 1.0).clip(-1.0, 4.0) + (safe_div(close, ema_mid) - 1.0).clip(-0.1, 0.2)
    return buy, sell, score


def obv_confirmation(df: pd.DataFrame, p: Mapping[str, Any]) -> tuple[pd.Series, pd.Series, pd.Series]:
    close = to_float(df["close"])
    obv_value = obv(close, df["volume"])
    obv_ma = ema(obv_value, p["obv_window"])
    breakout = close > to_float(df["high"]).rolling(int(p["breakout_window"]), min_periods=int(p["breakout_window"])).max().shift(1)
    vol = volume_ratio(df["volume"], max(10, int(p["breakout_window"]) // 2))
    ema_mid = ema(close, p["ema_window"])
    buy = (obv_value > obv_ma) & (obv_value.diff() > 0.0) & breakout & (vol > float(p["volume_min"])) & (close > ema_mid)
    sell = hold_exit(buy, p["hold_days"]) | (obv_value < obv_ma) | (close < ema_mid) | (close.pct_change(3) < -float(p["stop_loss"]))
    score = (safe_div(obv_value, obv_ma) - 1.0).clip(-0.5, 1.0) + close.pct_change(5).clip(-0.2, 0.3)
    return buy, sell, score


def candle_strength_continuation(df: pd.DataFrame, p: Mapping[str, Any]) -> tuple[pd.Series, pd.Series, pd.Series]:
    close = to_float(df["close"])
    body = body_ratio(df)
    close_loc = close_location(df)
    upper_shadow = upper_shadow_ratio(df)
    vol = volume_ratio(df["volume"], max(10, int(p["ret_window"])))
    ret_trend = close.pct_change(int(p["ret_window"]))
    ema_mid = ema(close, p["ema_window"])
    buy = (
        (close > to_float(df["open"]))
        & (body > float(p["body_min"]))
        & (close_loc > float(p["close_loc_min"]))
        & (ret_trend > float(p["ret_min"]))
        & (vol > float(p["volume_min"]))
        & (close > ema_mid)
    )
    sell = hold_exit(buy, p["hold_days"]) | (body < float(p["body_exit"])) | (close < ema_mid)
    score = body.clip(0.0, 1.0) + close_loc.clip(0.0, 1.0) - upper_shadow.clip(0.0, 1.0) + ret_trend.clip(-0.2, 0.4)
    return buy, sell, score


def gap_followthrough(df: pd.DataFrame, p: Mapping[str, Any]) -> tuple[pd.Series, pd.Series, pd.Series]:
    open_ = to_float(df["open"])
    close = to_float(df["close"])
    prev_close = close.shift(1)
    gap = safe_div(open_, prev_close) - 1.0
    gap_fill = to_float(df["low"]) <= prev_close * (1.0 - float(p["fill_allowance"]))
    vol = volume_ratio(df["volume"], max(10, int(p["ema_window"])))
    ema_mid = ema(close, p["ema_window"])
    buy = (
        gap.between(float(p["gap_min"]), float(p["gap_max"]))
        & (close > open_)
        & (~gap_fill.fillna(False))
        & (vol > float(p["volume_min"]))
        & (close > ema_mid)
    )
    sell = hold_exit(buy, p["hold_days"]) | (close < prev_close) | (close.pct_change(3) < -float(p["stop_loss"]))
    score = gap.clip(-0.1, 0.2) + (close / open_ - 1.0).clip(-0.1, 0.2) + 0.25 * (vol - 1.0).clip(-1.0, 3.0)
    return buy, sell, score


def rolling_vwap_reclaim(df: pd.DataFrame, p: Mapping[str, Any]) -> tuple[pd.Series, pd.Series, pd.Series]:
    close = to_float(df["close"])
    vwap = rolling_vwap(close, df["volume"], p["vwap_window"])
    vol = volume_ratio(df["volume"], max(10, int(p["vwap_window"]) // 2))
    ret_mom = close.pct_change(int(p["mom_window"]))
    reclaim = (close > vwap) & (close.shift(1) <= vwap.shift(1))
    buy = reclaim & (vol > float(p["volume_min"])) & (ret_mom > float(p["mom_min"]))
    sell = hold_exit(buy, p["hold_days"]) | (close < vwap) | (close.pct_change(3) < -float(p["stop_loss"]))
    score = (safe_div(close, vwap) - 1.0).clip(-0.2, 0.2) + ret_mom.clip(-0.2, 0.3) + 0.20 * (vol - 1.0).clip(-1.0, 3.0)
    return buy, sell, score


def roc_acceleration(df: pd.DataFrame, p: Mapping[str, Any]) -> tuple[pd.Series, pd.Series, pd.Series]:
    close = to_float(df["close"])
    roc_fast = close.pct_change(int(p["fast"]))
    roc_slow = close.pct_change(int(p["slow"]))
    accel = roc_fast - roc_fast.shift(int(p["accel_lookback"]))
    ema_mid = ema(close, p["ema_window"])
    buy = (
        (roc_fast > float(p["roc_entry"]))
        & (accel > 0.0)
        & (roc_slow > float(p["roc_slow_min"]))
        & (close > ema_mid)
    )
    sell = hold_exit(buy, p["hold_days"]) | (roc_fast < float(p["roc_exit"])) | (accel < 0.0)
    score = 1.4 * roc_fast.clip(-0.2, 0.4) + roc_slow.clip(-0.2, 0.4) + accel.clip(-0.2, 0.2)
    return buy, sell, score


def macd_reacceleration(df: pd.DataFrame, p: Mapping[str, Any]) -> tuple[pd.Series, pd.Series, pd.Series]:
    close = to_float(df["close"])
    macd_line, signal_line, hist = macd(close, p["fast"], p["slow"], p["signal"])
    ema_mid = ema(close, p["ema_window"])
    ema_slow = ema(close, p["slow_ema"])
    hist_turn = (hist > float(p["hist_entry"])) & (hist.shift(1) <= float(p["hist_entry"]))
    buy = hist_turn & (macd_line > signal_line) & (ema_mid > ema_slow) & (close > ema_mid)
    sell = hold_exit(buy, p["hold_days"]) | (hist < float(p["hist_exit"])) | (close < ema_mid) | (close.pct_change(5) < -float(p["stop_loss"]))
    score = hist.clip(-0.2, 0.3) + (hist - hist.shift(1)).clip(-0.2, 0.2) + (safe_div(ema_mid, ema_slow) - 1.0).clip(-0.2, 0.3)
    return buy, sell, score


PRICE_VOLUME_FAMILIES = {
    "volume_thrust": volume_thrust,
    "obv_confirmation": obv_confirmation,
    "candle_strength_continuation": candle_strength_continuation,
    "gap_followthrough": gap_followthrough,
    "rolling_vwap_reclaim": rolling_vwap_reclaim,
    "roc_acceleration": roc_acceleration,
    "macd_reacceleration": macd_reacceleration,
}
