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
    sort_spec=["-score", "-close_pos"],
    use_index_timing=True,
    portfolio_num_j=5,
    portfolio_num_i=2,
)

build_time_ok = build_time_ok_factory(
    index_code="399006.SZ",
    style="ma_slope",
    slow=60,
    slope_lag=6,
)


def _indicators(df: pd.DataFrame) -> None:
    price_range = (df["high"] - df["low"]).replace(0, np.nan)
    df["range5"] = df["high"].rolling(5, min_periods=5).max() / df["low"].rolling(5, min_periods=5).min() - 1.0
    df["range20"] = df["high"].rolling(20, min_periods=20).max() / df["low"].rolling(20, min_periods=20).min() - 1.0
    df["range_ratio"] = df["range5"] / df["range20"]
    df["high10_prev"] = df["high"].shift(1).rolling(10, min_periods=10).max()
    df["high20_prev"] = df["high"].shift(1).rolling(20, min_periods=20).max()
    df["low20_prev"] = df["low"].shift(1).rolling(20, min_periods=20).min()
    df["base_width20"] = df["high20_prev"] / df["low20_prev"] - 1.0
    df["ema10"] = compute_EMA(df["close"], span=10)
    df["ema20"] = compute_EMA(df["close"], span=20)
    df["ema50"] = compute_EMA(df["close"], span=50)
    df["ret_1"] = df["close"].pct_change(1)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_20"] = df["close"].pct_change(20)
    df["ret_60"] = df["close"].pct_change(60)
    df["gap"] = df["open"] / df["close"].shift(1) - 1.0
    df["vol_ma20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma20"]).replace([np.inf, -np.inf], np.nan)
    df["range_pct"] = (df["high"] - df["low"]) / df["close"]
    df["close_pos"] = ((df["close"] - df["low"]) / price_range).clip(lower=0.0, upper=1.0)
    df["body_pct"] = ((df["close"] - df["open"]).abs() / price_range).clip(lower=0.0, upper=1.0)
    df["upper_shadow_pct"] = (
        (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0.0) / price_range
    )


def _score(df: pd.DataFrame) -> None:
    compression_score = ((0.70 - df["range_ratio"]).clip(lower=-0.40, upper=0.70) / 0.70)
    breakout_score = (df["close"] / df["high10_prev"] - 1.0).clip(lower=-0.04, upper=0.12)
    trend_score = (
        0.75 * (df["ema20"] / df["ema50"] - 1.0).clip(lower=-0.04, upper=0.20)
        + 0.45 * df["ret_60"].clip(lower=-0.10, upper=0.90)
    )
    finish_score = (
        0.45 * df["close_pos"].clip(lower=0.0, upper=1.0)
        + 0.35 * df["body_pct"].clip(lower=0.0, upper=1.0)
        + 0.25 * (df["vol_ratio"] - 0.8).clip(lower=-0.4, upper=1.8)
    )
    penalty = (
        0.50 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
        + 0.20 * df["gap"].abs().clip(lower=0.0, upper=0.05)
    )
    raw_score = compression_score + breakout_score + trend_score + finish_score - penalty
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    trend_ok = (
        (df["ema20"] > df["ema50"])
        & (df["close"] > df["ema20"])
        & (df["ret_60"] > 0.10)
    )
    base_ok = (
        (df["range_ratio"].shift(1) <= 0.62)
        & (df["base_width20"] >= 0.040)
        & (df["base_width20"] <= 0.200)
        & (df["close"].shift(1) <= df["high20_prev"].shift(1) * 1.02)
    )
    breakout_ok = (
        (df["close"] > df["high10_prev"] * 1.001)
        & (df["ret_1"] >= 0.008)
        & (df["ret_1"] <= 0.055)
        & (df["close_pos"] >= 0.72)
        & (df["body_pct"] >= 0.30)
        & (df["upper_shadow_pct"] <= 0.14)
        & (df["gap"] >= -0.020)
        & (df["gap"] <= 0.030)
    )
    volume_ok = (df["vol_ratio"] >= 1.00) & (df["vol_ratio"] <= 2.50)
    buy_cond = trend_ok & base_ok.fillna(False) & breakout_ok & volume_ok

    time_exit = buy_cond.shift(5)
    take_profit = (df["ret_5"] >= 0.080) | (df["close"] >= df["high20_prev"] * 1.08)
    stop_loss = (
        (df["close"] < df["ema10"])
        | (df["range_ratio"] > 0.85)
        | (df["close"] < df["high10_prev"])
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
