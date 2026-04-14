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
    sort_spec=["-score", "-close_pos"],
    use_index_timing=True,
    portfolio_num_j=5,
    portfolio_num_i=2,
)

build_time_ok = build_time_ok_factory(
    index_code="399001.SZ",
    style="band_persistence",
    band_window=18,
)


def _indicators(df: pd.DataFrame) -> None:
    price_range = (df["high"] - df["low"]).replace(0, np.nan)
    df["sma10"] = compute_SMA(df["close"], window=10)
    df["sma20"] = compute_SMA(df["close"], window=20)
    df["sma50"] = compute_SMA(df["close"], window=50)
    df["stack_gap"] = (df["sma10"] / df["sma20"] - 1.0) + (df["sma20"] / df["sma50"] - 1.0)
    df["distance10"] = df["close"] / df["sma10"] - 1.0
    df["distance20"] = df["close"] / df["sma20"] - 1.0
    df["ret_1"] = df["close"].pct_change(1)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_20"] = df["close"].pct_change(20)
    df["ret_30"] = df["close"].pct_change(30)
    df["ret_60"] = df["close"].pct_change(60)
    df["vol_ma20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma20"]).replace([np.inf, -np.inf], np.nan)
    df["range_pct"] = (df["high"] - df["low"]) / df["close"]
    df["close_pos"] = ((df["close"] - df["low"]) / price_range).clip(lower=0.0, upper=1.0)
    df["body_pct"] = ((df["close"] - df["open"]).abs() / price_range).clip(lower=0.0, upper=1.0)
    df["upper_shadow_pct"] = (
        (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0.0) / price_range
    )


def _score(df: pd.DataFrame) -> None:
    trend_score = (
        0.90 * df["stack_gap"].clip(lower=-0.08, upper=0.36)
        + 0.60 * df["ret_30"].clip(lower=-0.10, upper=0.70)
        + 0.35 * df["ret_60"].clip(lower=-0.10, upper=1.00)
    )
    retest_score = (
        0.70 * (-df["distance10"].abs()).clip(lower=-0.05, upper=0.0)
        + 0.35 * (-df["distance20"].abs()).clip(lower=-0.08, upper=0.0)
    )
    finish_score = (
        0.40 * df["close_pos"].clip(lower=0.0, upper=1.0)
        + 0.30 * df["body_pct"].clip(lower=0.0, upper=1.0)
        + 0.20 * df["vol_ratio"].clip(lower=0.0, upper=2.0)
    )
    penalty = 0.45 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
    raw_score = trend_score + retest_score + finish_score - penalty
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    trend_ok = (
        (df["sma10"] > df["sma20"])
        & (df["sma20"] > df["sma50"])
        & (df["ret_30"] > 0.14)
        & (df["stack_gap"] > 0.08)
    )
    retest_ok = (
        (df["distance10"] >= -0.020)
        & (df["distance10"] <= 0.015)
        & (df["distance20"] >= -0.035)
        & (df["distance20"] <= 0.030)
        & (df["ret_5"] >= -0.035)
        & (df["ret_5"] <= 0.050)
    )
    quality_ok = (
        (df["ret_1"] >= -0.005)
        & (df["close"] >= df["sma10"])
        & (df["close_pos"] >= 0.58)
        & (df["body_pct"] >= 0.20)
        & (df["upper_shadow_pct"] <= 0.20)
        & (df["vol_ratio"] >= 0.85)
        & (df["vol_ratio"] <= 1.80)
        & (df["range_pct"] <= 0.080)
    )
    buy_cond = trend_ok & retest_ok & quality_ok

    time_exit = buy_cond.shift(8)
    take_profit = (df["ret_20"] >= 0.200) | (df["close"] >= df["sma10"] * 1.08)
    stop_loss = (
        (df["close"] < df["sma20"])
        | (df["sma10"] < df["sma20"])
        | ((df["ret_5"] <= -0.035) & (df["close"] < df["sma10"]))
    )
    sell_cond = time_exit | take_profit | stop_loss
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
