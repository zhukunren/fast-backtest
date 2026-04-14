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

STRATEGY_META = make_strategy_meta(
    use_index_timing=True,
    portfolio_num_j=1,
    portfolio_num_i=6,
)

build_time_ok = build_time_ok_factory(
    index_code="399001.SZ",
    style="band_persistence",
    band_window=18,
)


def _indicators(df: pd.DataFrame) -> None:
    df["range_5"] = df["high"].rolling(5, min_periods=5).max() / df["low"].rolling(5, min_periods=5).min() - 1.0
    df["range_20"] = df["high"].rolling(20, min_periods=20).max() / df["low"].rolling(20, min_periods=20).min() - 1.0
    df["range_ratio"] = df["range_5"] / df["range_20"]
    df["high_10"] = df["high"].rolling(10, min_periods=10).max()
    df["ema_10"] = compute_EMA(df["close"], span=10)
    df["ema_20"] = compute_EMA(df["close"], span=20)
    df["ema_50"] = compute_EMA(df["close"], span=50)
    df["ret_20"] = df["close"].pct_change(20)
    df["gap"] = df["open"] / df["close"].shift(1) - 1.0
    df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = df["volume"] / df["vol_ma_20"]
    candle_range = (df["high"] - df["low"]).replace(0, np.nan)
    df["range_pct"] = candle_range / df["close"]
    df["close_pos"] = (df["close"] - df["low"]) / candle_range
    df["body_pct"] = (df["close"] - df["open"]).abs() / candle_range


def _score(df: pd.DataFrame) -> None:
    ratio = (1.0 - df["range_ratio"]).clip(lower=-1.0, upper=1.0)
    breakout = (df["close"] / df["high_10"].shift(1) - 1.0).clip(lower=-0.10, upper=0.15)
    trend = (df["ema_20"] / df["ema_50"] - 1.0).clip(lower=-0.08, upper=0.18)
    liquidity = df["vol_ratio"].clip(lower=0.0, upper=3.0)
    finish = df["close_pos"].clip(lower=0.0, upper=1.0)
    body = df["body_pct"].clip(lower=0.0, upper=1.0)
    raw_score = (
        0.8 * ratio
        + 0.8 * breakout
        + 0.6 * trend
        + 0.2 * liquidity
        + 0.30 * finish
        + 0.20 * body
        - 0.25 * df["range_pct"].clip(lower=0.0, upper=0.12)
        - 0.15 * df["gap"].abs().clip(lower=0.0, upper=0.06)
    )
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    compress_ok = df["range_ratio"].shift(1) < 0.55
    breakout_ok = df["close"] > df["high_10"].shift(1)
    trend_ok = (df["ema_20"] > df["ema_50"]) & (df["ret_20"] > 0.03)
    buy_cond = compress_ok & breakout_ok & trend_ok & (df["vol_ratio"] > 1.0)

    time_exit = buy_cond.shift(8)
    sell_cond = (
        time_exit
        | (df["close"] < df["ema_20"])
        | (df["range_ratio"] > 0.75)
        | (df["ret_20"] > 0.18)
        | ((df["close"] < df["high_10"].shift(1)) & (df["close"] < df["ema_10"]))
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
