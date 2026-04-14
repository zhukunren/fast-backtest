from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.generated._manual_support import (
    build_time_ok_factory,
    finalize_score,
    make_strategy_meta,
    run_template_strategy,
)


def _to_float_series(values: pd.Series) -> pd.Series:
    if isinstance(values, pd.Series):
        return values.astype("float64", copy=False)
    return pd.Series(values, dtype="float64")

def compute_EMA(series: pd.Series, span: int = 20) -> pd.Series:
    series = _to_float_series(series)
    return series.ewm(span=span, adjust=False, min_periods=span).mean()

def compute_RSI(series: pd.Series, period: int = 14) -> pd.Series:
    series = _to_float_series(series)
    delta = series.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.rolling(window=period, min_periods=period).mean()
    avg_loss = loss.rolling(window=period, min_periods=period).mean()
    rs = avg_gain / avg_loss.mask(avg_loss == 0.0)
    return 100.0 - (100.0 / (1.0 + rs))

STRATEGY_META = make_strategy_meta(
    use_index_timing=True,
    portfolio_num_j=1,
    portfolio_num_i=6,
)

build_time_ok = build_time_ok_factory(
    index_code="000300.SH",
    style="ma_cross",
    fast=8,
    slow=40,
)


def _indicators(df: pd.DataFrame) -> None:
    df["rsi_6"] = compute_RSI(df["close"], period=6)
    df["rsi_14"] = compute_RSI(df["close"], period=14)
    df["ema_10"] = compute_EMA(df["close"], span=10)
    df["ema_20"] = compute_EMA(df["close"], span=20)
    df["ema_50"] = compute_EMA(df["close"], span=50)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_20"] = df["close"].pct_change(20)
    df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = df["volume"] / df["vol_ma_20"]
    candle_range = (df["high"] - df["low"]).replace(0, np.nan)
    df["range_pct"] = candle_range / df["close"]
    df["close_pos"] = (df["close"] - df["low"]) / candle_range
    df["body_pct"] = (df["close"] - df["open"]).abs() / candle_range


def _score(df: pd.DataFrame) -> None:
    stack = ((df["rsi_6"] - df["rsi_14"]) / 20.0).clip(lower=-2.0, upper=2.0)
    regime = ((df["rsi_14"] - 50.0) / 20.0).clip(lower=-2.0, upper=2.0)
    trend = (df["ema_20"] / df["ema_50"] - 1.0).clip(lower=-0.08, upper=0.18)
    finish = df["close_pos"].clip(lower=0.0, upper=1.0)
    raw_score = 0.8 * stack + 0.7 * regime + 0.6 * trend + 0.2 * finish
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    trend_ok = (
        (df["ema_10"] > df["ema_20"])
        & (df["ema_20"] > df["ema_50"])
        & (df["ret_20"] > 0.05)
        & (df["close"] > df["ema_20"])
    )
    stack_ok = (
        (df["rsi_6"] > df["rsi_14"])
        & (df["rsi_14"] > 52)
        & (df["rsi_14"] < 68)
        & (df["rsi_6"].shift(1) <= df["rsi_14"].shift(1))
    )
    quality_ok = (
        (df["vol_ratio"] > 0.90)
        & (df["vol_ratio"] < 2.00)
        & (df["range_pct"] < 0.075)
        & (df["close_pos"] > 0.54)
        & (df["body_pct"] > 0.15)
    )
    buy_cond = trend_ok & stack_ok & quality_ok

    time_exit = buy_cond.shift(6)
    sell_cond = (
        time_exit
        | (df["rsi_6"] < df["rsi_14"])
        | (df["close"] < df["ema_20"])
        | (df["rsi_6"] > 82)
        | ((df["ret_5"] < -0.035) & (df["close"] < df["ema_10"]))
    )
    return buy_cond, sell_cond


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    return run_template_strategy(
        df,
        strategy_meta=STRATEGY_META,
        build_time_ok=build_time_ok,
        indicators_block=_indicators,
        score_block=_score,
        conditions_block=_conditions,
    )
