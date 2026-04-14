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

def compute_SMA(series: pd.Series, window: int = 20) -> pd.Series:
    series = _to_float_series(series)
    return series.rolling(window=window, min_periods=window).mean()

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
    df["sma_10"] = compute_SMA(df["close"], window=10)
    df["sma_20"] = compute_SMA(df["close"], window=20)
    df["sma_50"] = compute_SMA(df["close"], window=50)
    df["sma_120"] = compute_SMA(df["close"], window=120)
    df["stack_gap"] = (
        df["sma_10"] / df["sma_20"] - 1.0
        + df["sma_20"] / df["sma_50"] - 1.0
    )
    df["distance_10"] = df["close"] / df["sma_10"] - 1.0
    df["distance_20"] = df["close"] / df["sma_20"] - 1.0
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_20"] = df["close"].pct_change(20)
    df["ret_30"] = df["close"].pct_change(30)
    df["ma20_slope"] = df["sma_20"] / df["sma_20"].shift(5) - 1.0
    df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = df["volume"] / df["vol_ma_20"]
    candle_range = (df["high"] - df["low"]).replace(0, np.nan)
    df["range_pct"] = candle_range / df["close"]
    df["close_pos"] = (df["close"] - df["low"]) / candle_range
    df["body_pct"] = (df["close"] - df["open"]).abs() / candle_range


def _score(df: pd.DataFrame) -> None:
    stack = df["stack_gap"].clip(lower=-0.08, upper=0.22)
    retest = (-df["distance_10"].abs()).clip(lower=-0.04, upper=0.0)
    trend = df["ret_30"].clip(lower=-0.08, upper=0.35)
    support = (-df["distance_20"].abs()).clip(lower=-0.05, upper=0.0)
    finish = df["close_pos"].clip(lower=0.0, upper=1.0)
    liquidity = df["vol_ratio"].clip(lower=0.0, upper=2.5)
    raw_score = (
        0.9 * stack
        + 0.8 * retest
        + 0.7 * trend
        + 0.5 * support
        + 0.3 * finish
        + 0.2 * liquidity
    )
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    stack_ok = (
        (df["sma_10"] > df["sma_20"])
        & (df["sma_20"] > df["sma_50"])
        & (df["sma_50"] > df["sma_120"])
        & (df["ret_30"] > 0.08)
        & (df["ma20_slope"] > 0.0)
    )
    retest_ok = (
        (df["distance_10"] > -0.018)
        & (df["distance_10"] < 0.010)
        & (df["distance_20"] > -0.030)
    )
    quality_ok = (
        (df["vol_ratio"] > 0.90)
        & (df["vol_ratio"] < 1.80)
        & (df["range_pct"] < 0.075)
        & (df["close_pos"] > 0.56)
        & (df["body_pct"] > 0.20)
    )
    buy_cond = stack_ok & retest_ok & quality_ok

    time_exit = buy_cond.shift(9)
    sell_cond = (
        time_exit
        | (df["close"] < df["sma_20"])
        | (df["sma_10"] < df["sma_20"])
        | (df["ret_20"] > 0.16)
        | ((df["ret_5"] < -0.035) & (df["close"] < df["sma_10"]))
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
