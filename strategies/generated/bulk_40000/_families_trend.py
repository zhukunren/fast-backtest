from __future__ import annotations

from typing import Any, Mapping

import numpy as np
import pandas as pd

from ._indicators import aroon, atr, ema, hold_exit, safe_div, sma, to_float, volume_ratio


def trend_returns(close: pd.Series) -> tuple[pd.Series, pd.Series, pd.Series]:
    close = to_float(close)
    return close.pct_change(1), close.pct_change(5), close.pct_change(20)


def ema_pullback_trend(df: pd.DataFrame, p: Mapping[str, Any]) -> tuple[pd.Series, pd.Series, pd.Series]:
    close = to_float(df["close"])
    fast = ema(close, p["fast"])
    mid = ema(close, p["mid"])
    slow = ema(close, p["slow"])
    ret1, ret5, ret20 = trend_returns(close)
    pullback = safe_div(close, mid) - 1.0
    vol = volume_ratio(df["volume"], max(10, int(p["mid"])))
    trend_ok = (fast > mid) & (mid > slow)
    buy = (
        trend_ok
        & pullback.between(-float(p["pullback_low"]), float(p["pullback_high"]))
        & (ret20 > float(p["momentum_min"]))
        & (ret1 > float(p["rebound_floor"]))
        & (vol > float(p["volume_min"]))
    )
    sell = (
        hold_exit(buy, p["hold_days"])
        | (close < mid * (1.0 - float(p["stop_loss"]) * 0.5))
        | (ret5 > float(p["take_profit"]))
        | (ret5 < -float(p["stop_loss"]))
    )
    score = (
        (safe_div(fast, slow) - 1.0).clip(-0.2, 0.3)
        + 1.5 * ret20.clip(-0.2, 0.6)
        - pullback.abs().clip(0.0, 0.12)
        + 0.25 * (vol - 1.0).clip(-1.0, 3.0)
    )
    return buy, sell, score


def sma_cross_trend(df: pd.DataFrame, p: Mapping[str, Any]) -> tuple[pd.Series, pd.Series, pd.Series]:
    close = to_float(df["close"])
    fast = sma(close, p["fast"])
    mid = sma(close, p["mid"])
    slow = sma(close, p["slow"])
    slope = safe_div(mid, mid.shift(int(p["slope_lookback"]))) - 1.0
    cross_up = (fast > mid) & (fast.shift(1) <= mid.shift(1))
    ret1, ret5, ret20 = trend_returns(close)
    buy = cross_up & (mid > slow) & (slope > float(p["slope_min"])) & (close > slow) & (ret1 > -0.03)
    sell = (
        hold_exit(buy, p["hold_days"])
        | (fast < mid)
        | (close < slow)
        | (ret5 > float(p["take_profit"]))
        | (ret5 < -float(p["stop_loss"]))
    )
    score = slope.clip(-0.2, 0.3) + (safe_div(fast, slow) - 1.0).clip(-0.2, 0.3) + ret20.clip(-0.2, 0.6)
    return buy, sell, score


def donchian_breakout(df: pd.DataFrame, p: Mapping[str, Any]) -> tuple[pd.Series, pd.Series, pd.Series]:
    close = to_float(df["close"])
    high = to_float(df["high"])
    low = to_float(df["low"])
    upper = high.rolling(int(p["entry_window"]), min_periods=int(p["entry_window"])).max().shift(1)
    lower = low.rolling(int(p["exit_window"]), min_periods=int(p["exit_window"])).min().shift(1)
    vol = volume_ratio(df["volume"], max(10, int(p["entry_window"]) // 2))
    breakout_strength = safe_div(close, upper) - 1.0
    buy = (close > upper * (1.0 + float(p["break_buffer"]))) & (vol > float(p["volume_min"]))
    sell = hold_exit(buy, p["hold_days"]) | (close < lower) | (breakout_strength < -float(p["stop_loss"]))
    score = breakout_strength.clip(-0.15, 0.3) + 0.30 * (vol - 1.0).clip(-1.0, 3.0)
    return buy, sell, score


def adx_strength_breakout(df: pd.DataFrame, p: Mapping[str, Any]) -> tuple[pd.Series, pd.Series, pd.Series]:
    high = to_float(df["high"])
    low = to_float(df["low"])
    close = to_float(df["close"])
    period = int(p["adx_period"])
    up_move = high.diff()
    down_move = -low.diff()
    plus_dm = up_move.where((up_move > down_move) & (up_move > 0.0), 0.0)
    minus_dm = down_move.where((down_move > up_move) & (down_move > 0.0), 0.0)
    atr_value = atr(high, low, close, period)
    plus_di = 100.0 * plus_dm.rolling(period, min_periods=period).sum() / atr_value.replace(0.0, np.nan)
    minus_di = 100.0 * minus_dm.rolling(period, min_periods=period).sum() / atr_value.replace(0.0, np.nan)
    dx = 100.0 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0.0, np.nan)
    adx = dx.rolling(period, min_periods=period).mean()
    ema_mid = ema(close, p["ema_window"])
    buy = (
        (adx > float(p["adx_min"]))
        & (adx > adx.shift(1))
        & (plus_di > minus_di * (1.0 + float(p["di_gap"])))
        & (close > ema_mid)
    )
    ret5 = close.pct_change(5)
    sell = hold_exit(buy, p["hold_days"]) | (plus_di < minus_di) | (close < ema_mid) | (ret5 < -float(p["stop_loss"]))
    score = (adx / 50.0).clip(0.0, 2.0) + ((plus_di - minus_di) / 100.0).clip(-1.0, 1.0) + ret5.clip(-0.2, 0.4)
    return buy, sell, score


def aroon_trend_resume(df: pd.DataFrame, p: Mapping[str, Any]) -> tuple[pd.Series, pd.Series, pd.Series]:
    close = to_float(df["close"])
    aroon_up, aroon_down = aroon(df["high"], df["low"], p["aroon_window"])
    ema_mid = ema(close, p["ema_window"])
    ret10 = close.pct_change(10)
    spread = aroon_up - aroon_down
    buy = (
        (aroon_up > float(p["up_min"]))
        & (aroon_down < float(p["down_max"]))
        & (close > ema_mid)
        & (ret10 > float(p["ret_min"]))
    )
    sell = hold_exit(buy, p["hold_days"]) | (aroon_up < aroon_down) | (close < ema_mid)
    score = (spread / 100.0).clip(-1.0, 1.0) + ret10.clip(-0.2, 0.4)
    return buy, sell, score


def multi_ma_stack(df: pd.DataFrame, p: Mapping[str, Any]) -> tuple[pd.Series, pd.Series, pd.Series]:
    close = to_float(df["close"])
    ma1 = sma(close, p["ma1"])
    ma2 = ema(close, p["ma2"])
    ma3 = sma(close, p["ma3"])
    ma4 = ema(close, p["ma4"])
    vol = volume_ratio(df["volume"], max(10, int(p["ma3"]) // 2))
    pullback = (safe_div(close, ma2) - 1.0).abs()
    ret20 = close.pct_change(20)
    trend_ok = (ma1 > ma2) & (ma2 > ma3) & (ma3 > ma4)
    buy = trend_ok & (pullback < float(p["pullback_band"])) & (vol > float(p["volume_min"])) & (ret20 > 0.0)
    sell = hold_exit(buy, p["hold_days"]) | (close < ma3) | (close.pct_change(5) < -float(p["stop_loss"]))
    score = (safe_div(ma1, ma4) - 1.0).clip(-0.2, 0.3) - pullback.clip(0.0, 0.08) + ret20.clip(-0.2, 0.5)
    return buy, sell, score


TREND_FAMILIES = {
    "ema_pullback_trend": ema_pullback_trend,
    "sma_cross_trend": sma_cross_trend,
    "donchian_breakout": donchian_breakout,
    "adx_strength_breakout": adx_strength_breakout,
    "aroon_trend_resume": aroon_trend_resume,
    "multi_ma_stack": multi_ma_stack,
}
