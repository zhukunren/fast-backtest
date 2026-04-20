from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


def to_float(series: pd.Series | Any) -> pd.Series:
    return pd.to_numeric(series, errors="coerce").astype("float64")


def safe_div(left: pd.Series, right: pd.Series) -> pd.Series:
    denom = to_float(right).replace(0.0, np.nan)
    return to_float(left) / denom


def sma(series: pd.Series, window: int) -> pd.Series:
    window = int(window)
    return to_float(series).rolling(window, min_periods=window).mean()


def ema(series: pd.Series, span: int) -> pd.Series:
    span = int(span)
    return to_float(series).ewm(span=span, adjust=False, min_periods=span).mean()


def true_range(high: pd.Series, low: pd.Series, close: pd.Series) -> pd.Series:
    high = to_float(high)
    low = to_float(low)
    close = to_float(close)
    prev_close = close.shift(1)
    return pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)


def atr(high: pd.Series, low: pd.Series, close: pd.Series, window: int) -> pd.Series:
    window = int(window)
    return true_range(high, low, close).rolling(window, min_periods=window).mean()


def rsi(close: pd.Series, window: int) -> pd.Series:
    window = int(window)
    close = to_float(close)
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.rolling(window, min_periods=window).mean()
    avg_loss = loss.rolling(window, min_periods=window).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    return 100.0 - (100.0 / (1.0 + rs))


def macd(close: pd.Series, fast: int, slow: int, signal: int) -> tuple[pd.Series, pd.Series, pd.Series]:
    ema_fast = ema(close, int(fast))
    ema_slow = ema(close, int(slow))
    macd_line = ema_fast - ema_slow
    signal_line = macd_line.ewm(
        span=int(signal),
        adjust=False,
        min_periods=int(signal),
    ).mean()
    hist = macd_line - signal_line
    return macd_line, signal_line, hist


def stochastic(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    k_window: int,
    d_window: int,
) -> tuple[pd.Series, pd.Series]:
    k_window = int(k_window)
    d_window = int(d_window)
    low_min = to_float(low).rolling(k_window, min_periods=k_window).min()
    high_max = to_float(high).rolling(k_window, min_periods=k_window).max()
    denom = (high_max - low_min).replace(0.0, np.nan)
    k = 100.0 * (to_float(close) - low_min) / denom
    d = k.rolling(d_window, min_periods=d_window).mean()
    return k, d


def cci(high: pd.Series, low: pd.Series, close: pd.Series, window: int) -> pd.Series:
    window = int(window)
    tp = (to_float(high) + to_float(low) + to_float(close)) / 3.0
    mean_tp = tp.rolling(window, min_periods=window).mean()
    mean_dev = (tp - mean_tp).abs().rolling(window, min_periods=window).mean()
    return (tp - mean_tp) / (0.015 * mean_dev.replace(0.0, np.nan))


def mfi(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    volume: pd.Series,
    window: int,
) -> pd.Series:
    window = int(window)
    tp = (to_float(high) + to_float(low) + to_float(close)) / 3.0
    raw_money = tp * to_float(volume)
    delta = tp.diff()
    pos = raw_money.where(delta > 0.0, 0.0)
    neg = raw_money.where(delta < 0.0, 0.0).abs()
    pos_sum = pos.rolling(window, min_periods=window).sum()
    neg_sum = neg.rolling(window, min_periods=window).sum()
    ratio = pos_sum / neg_sum.replace(0.0, np.nan)
    return 100.0 - (100.0 / (1.0 + ratio))


def obv(close: pd.Series, volume: pd.Series) -> pd.Series:
    direction = np.sign(to_float(close).diff()).fillna(0.0)
    return (direction * to_float(volume)).cumsum()


def rolling_zscore(series: pd.Series, window: int) -> pd.Series:
    window = int(window)
    mean = sma(series, window)
    std = to_float(series).rolling(window, min_periods=window).std()
    return (to_float(series) - mean) / std.replace(0.0, np.nan)


def rolling_vwap(close: pd.Series, volume: pd.Series, window: int) -> pd.Series:
    window = int(window)
    close = to_float(close)
    volume = to_float(volume)
    turnover = (close * volume).rolling(window, min_periods=window).sum()
    volume_sum = volume.rolling(window, min_periods=window).sum()
    return turnover / volume_sum.replace(0.0, np.nan)


def aroon(high: pd.Series, low: pd.Series, window: int) -> tuple[pd.Series, pd.Series]:
    window = int(window)
    high_idx = to_float(high).rolling(window, min_periods=window).apply(np.argmax, raw=True)
    low_idx = to_float(low).rolling(window, min_periods=window).apply(np.argmin, raw=True)
    aroon_up = 100.0 * (high_idx + 1.0) / float(window)
    aroon_down = 100.0 * (low_idx + 1.0) / float(window)
    return aroon_up, aroon_down


def close_location(df: pd.DataFrame) -> pd.Series:
    denom = (to_float(df["high"]) - to_float(df["low"])).replace(0.0, np.nan)
    location = (to_float(df["close"]) - to_float(df["low"])) / denom
    return location.clip(lower=0.0, upper=1.0)


def body_ratio(df: pd.DataFrame) -> pd.Series:
    denom = (to_float(df["high"]) - to_float(df["low"])).replace(0.0, np.nan)
    body = (to_float(df["close"]) - to_float(df["open"])).abs()
    return (body / denom).clip(lower=0.0)


def lower_shadow_ratio(df: pd.DataFrame) -> pd.Series:
    denom = (to_float(df["high"]) - to_float(df["low"])).replace(0.0, np.nan)
    lower_shadow = (to_float(df[["open", "close"]].min(axis=1)) - to_float(df["low"])).clip(lower=0.0)
    return (lower_shadow / denom).clip(lower=0.0)


def upper_shadow_ratio(df: pd.DataFrame) -> pd.Series:
    denom = (to_float(df["high"]) - to_float(df["low"])).replace(0.0, np.nan)
    upper_shadow = (to_float(df["high"]) - to_float(df[["open", "close"]].max(axis=1))).clip(lower=0.0)
    return (upper_shadow / denom).clip(lower=0.0)


def volume_ratio(volume: pd.Series, window: int) -> pd.Series:
    window = int(window)
    base = to_float(volume).rolling(window, min_periods=window).mean()
    return safe_div(volume, base).replace([np.inf, -np.inf], np.nan)


def hold_exit(buy_cond: pd.Series, hold_days: int) -> pd.Series:
    series = pd.Series(buy_cond, copy=False, dtype="bool")
    return series.shift(int(hold_days), fill_value=False).astype(bool)


def safe_score(score: pd.Series) -> pd.Series:
    out = pd.Series(score, copy=False)
    out = pd.to_numeric(out, errors="coerce").replace([np.inf, -np.inf], np.nan)
    return out.fillna(-1e9).astype(float)
