from __future__ import annotations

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
    portfolio_num_i=10,
)

build_time_ok = build_time_ok_factory(
    index_code="399001.SZ",
    style="dual_momentum",
    momentum_short=8,
    momentum_long=20,
)


def _indicators(df: pd.DataFrame) -> None:
    spread = (df["high"] - df["low"]).replace(0, pd.NA)
    body = (df["close"] - df["open"]).abs()
    upper_shadow = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0)

    df["ema_20"] = compute_EMA(df["close"], span=20)
    df["ema_50"] = compute_EMA(df["close"], span=50)
    df["ret_1"] = df["close"].pct_change(1)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_20"] = df["close"].pct_change(20)
    df["ret_60"] = df["close"].pct_change(60)
    df["high_5_prev"] = df["high"].shift(1).rolling(5, min_periods=5).max()
    df["low_5_prev"] = df["low"].shift(1).rolling(5, min_periods=5).min()
    df["high_20_prev"] = df["high"].shift(1).rolling(20, min_periods=20).max()
    df["low_20_prev"] = df["low"].shift(1).rolling(20, min_periods=20).min()
    df["range_5"] = df["high_5_prev"] / df["low_5_prev"] - 1.0
    df["range_20"] = df["high_20_prev"] / df["low_20_prev"] - 1.0
    df["range_reset"] = df["range_5"] / df["range_20"]
    df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = df["volume"] / df["vol_ma_20"]
    df["range_pct"] = spread / df["close"]
    df["body_pct"] = body / spread
    df["upper_shadow_pct"] = upper_shadow / spread
    df["close_pos"] = (df["close"] - df["low"]) / spread


def _score(df: pd.DataFrame) -> None:
    trend = (
        0.8 * (df["ema_20"] / df["ema_50"] - 1.0).clip(lower=-0.05, upper=0.18)
        + 0.5 * df["ret_60"].clip(lower=-0.08, upper=0.60)
    )
    reset = (1.0 - df["range_reset"]).clip(lower=-1.0, upper=1.0)
    breakout = (
        0.9 * (df["close"] / df["high_5_prev"] - 1.0).clip(lower=-0.03, upper=0.08)
        + 0.4 * (df["close"] / df["high_20_prev"] - 1.0).clip(lower=-0.05, upper=0.10)
    )
    bar = (
        0.4 * df["close_pos"].clip(lower=0.0, upper=1.0)
        + 0.2 * df["body_pct"].clip(lower=0.0, upper=1.0)
        - 0.4 * df["upper_shadow_pct"].clip(lower=0.0, upper=0.30)
    )
    raw_score = trend + reset + breakout + bar
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    trend_ok = (
        (df["ema_20"] > df["ema_50"] * 1.004)
        & (df["ret_20"] > 0.04)
        & (df["ret_60"] > 0.06)
    )
    reset_ok = (
        df["range_5"].between(0.018, 0.085)
        & (df["range_20"] < 0.220)
        & (df["range_reset"] < 0.62)
        & df["ret_3"].between(-0.020, 0.020)
    )
    breakout_ok = (
        df["ret_1"].between(0.002, 0.045)
        & (df["close"] > df["high_5_prev"] * 1.002)
        & (df["close"] > df["high_20_prev"] * 0.990)
    )
    quality_ok = (
        df["vol_ratio"].between(0.85, 1.90)
        & df["range_pct"].between(0.020, 0.090)
        & (df["close_pos"] > 0.62)
        & (df["body_pct"] > 0.16)
        & (df["upper_shadow_pct"] < 0.16)
    )
    buy_cond = trend_ok & reset_ok & breakout_ok & quality_ok

    time_exit = buy_cond.shift(6)
    take_profit = (df["ret_5"] > 0.080) | (df["close"] > df["high_20_prev"] * 1.040)
    stop_loss = (
        (df["close"] < df["ema_20"])
        | (df["close"] < df["high_5_prev"] * 0.990)
        | (df["ret_3"] < -0.040)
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
