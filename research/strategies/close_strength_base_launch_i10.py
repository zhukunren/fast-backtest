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
    index_code="399001.SZ",
    style="band_persistence",
    band_window=18,
)


def _indicators(df: pd.DataFrame) -> None:
    price_range = (df["high"] - df["low"]).replace(0, np.nan)
    upper_shadow = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0.0)
    df["close_pos"] = ((df["close"] - df["low"]) / price_range).clip(lower=0.0, upper=1.0)
    df["body_ratio"] = ((df["close"] - df["open"]).abs() / price_range).clip(lower=0.0, upper=1.0)
    df["upper_shadow_pct"] = (upper_shadow / price_range).clip(lower=0.0, upper=1.0)
    df["high12_prev"] = df["high"].shift(1).rolling(12, min_periods=12).max()
    df["high20_prev"] = df["high"].shift(1).rolling(20, min_periods=20).max()
    df["low10_prev"] = df["low"].shift(1).rolling(10, min_periods=10).min()
    df["base_width10"] = df["high12_prev"] / df["low10_prev"] - 1.0
    df["ema20"] = compute_EMA(df["close"], span=20)
    df["ema50"] = compute_EMA(df["close"], span=50)
    df["ret_1"] = df["close"].pct_change(1)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_20"] = df["close"].pct_change(20)
    df["ret_60"] = df["close"].pct_change(60)
    df["range_pct"] = (df["high"] - df["low"]) / df["close"]
    df["range_ma5_prev"] = df["range_pct"].rolling(5, min_periods=5).mean().shift(1)
    df["gap"] = df["open"] / df["close"].shift(1) - 1.0
    df["vol_ma20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma20"]).replace([np.inf, -np.inf], np.nan)


def _score(df: pd.DataFrame) -> None:
    close_strength = (df["close_pos"] - 0.5).clip(lower=-0.5, upper=0.5)
    conviction = df["body_ratio"].clip(lower=0.0, upper=1.0)
    breakout = (df["close"] / df["high12_prev"] - 1.0).clip(lower=-0.05, upper=0.12)
    trend = (
        0.60 * (df["ema20"] / df["ema50"] - 1.0).clip(lower=-0.04, upper=0.18)
        + 0.35 * df["ret_60"].clip(lower=-0.10, upper=0.90)
    )
    base_score = ((0.14 - df["base_width10"]).clip(lower=0.0, upper=0.14) / 0.14)
    penalty = (
        0.45 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
        + 0.20 * df["gap"].abs().clip(lower=0.0, upper=0.05)
    )
    raw_score = close_strength + conviction + breakout + trend + 0.50 * base_score - penalty
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    trend_ok = (
        (df["ema20"] > df["ema50"])
        & (df["ret_20"] > 0.05)
        & (df["ret_60"] > 0.15)
    )
    base_ok = (
        (df["base_width10"] >= 0.030)
        & (df["base_width10"] <= 0.130)
        & (df["range_ma5_prev"] <= 0.045)
        & (df["close"].shift(1) <= df["high20_prev"].shift(1) * 1.02)
    )
    launch_ok = (
        (df["close"] > df["high12_prev"] * 1.001)
        & (df["close_pos"] >= 0.80)
        & (df["body_ratio"] >= 0.48)
        & (df["upper_shadow_pct"] <= 0.10)
        & (df["range_pct"] >= 0.025)
        & (df["range_pct"] <= 0.085)
        & (df["gap"] >= -0.010)
        & (df["gap"] <= 0.030)
    )
    volume_ok = (df["vol_ratio"] >= 0.95) & (df["vol_ratio"] <= 2.20)
    buy_cond = trend_ok & base_ok.fillna(False) & launch_ok & volume_ok

    time_exit = buy_cond.shift(4)
    take_profit = (df["ret_3"] >= 0.050) | (df["close"] >= df["ema20"] * 1.08)
    stop_loss = (
        (df["close"] < df["ema20"])
        | (df["close_pos"] < 0.45)
        | (df["ret_1"] <= -0.045)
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
