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

def compute_ATR(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    period: int = 14,
) -> pd.Series:
    high = _to_float_series(high)
    low = _to_float_series(low)
    close = _to_float_series(close)
    prev_close = close.shift(1)
    true_range = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return true_range.rolling(window=period, min_periods=period).mean()

STRATEGY_META = make_strategy_meta(
    use_index_timing=True,
    portfolio_num_j=1,
    portfolio_num_i=10,
)

build_time_ok = build_time_ok_factory(
    index_code="399001.SZ",
    style="ma_slope",
    slow=55,
    slope_lag=5,
)


def _indicators(df: pd.DataFrame) -> None:
    spread = (df["high"] - df["low"]).replace(0, pd.NA)
    body = (df["close"] - df["open"]).abs()
    upper_shadow = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0)

    df["ema_20"] = compute_EMA(df["close"], span=20)
    df["ema_50"] = compute_EMA(df["close"], span=50)
    df["atr_14"] = compute_ATR(df["high"], df["low"], df["close"], period=14)
    df["k_mid"] = df["ema_20"]
    df["k_upper"] = df["ema_20"] + 1.5 * df["atr_14"]
    df["k_lower"] = df["ema_20"] - 1.5 * df["atr_14"]
    df["ret_1"] = df["close"].pct_change(1)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_20"] = df["close"].pct_change(20)
    df["ret_60"] = df["close"].pct_change(60)
    df["mid_gap"] = df["close"] / df["k_mid"] - 1.0
    df["high_5_prev"] = df["high"].shift(1).rolling(5, min_periods=5).max()
    df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = df["volume"] / df["vol_ma_20"]
    df["range_pct"] = spread / df["close"]
    df["body_pct"] = body / spread
    df["upper_shadow_pct"] = upper_shadow / spread
    df["close_pos"] = (df["close"] - df["low"]) / spread


def _score(df: pd.DataFrame) -> None:
    trend = (
        0.7 * (df["ema_20"] / df["ema_50"] - 1.0).clip(lower=-0.04, upper=0.18)
        + 0.5 * df["ret_60"].clip(lower=-0.08, upper=0.50)
    )
    mid_fit = -((df["mid_gap"] - 0.006).abs()).clip(lower=0.0, upper=0.050)
    trigger = (
        0.7 * df["ret_1"].clip(lower=-0.02, upper=0.05)
        + 0.4 * (df["close"] / df["high_5_prev"] - 1.0).clip(lower=-0.03, upper=0.06)
    )
    bar = (
        0.3 * df["close_pos"].clip(lower=0.0, upper=1.0)
        + 0.3 * df["body_pct"].clip(lower=0.0, upper=1.0)
        - 0.3 * df["upper_shadow_pct"].clip(lower=0.0, upper=0.30)
    )
    raw_score = trend + mid_fit + trigger + bar
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    trend_ok = (
        (df["ema_20"] > df["ema_50"] * 1.003)
        & (df["ret_20"] > 0.04)
        & (df["ret_60"] > 0.04)
    )
    reentry_ok = (
        (df["low"] <= df["k_mid"] * 1.005)
        & (df["close"] >= df["k_mid"] * 1.002)
        & df["mid_gap"].between(0.002, 0.030)
        & df["ret_3"].between(-0.020, 0.020)
    )
    quality_ok = (
        df["vol_ratio"].between(0.75, 1.60)
        & df["range_pct"].between(0.018, 0.075)
        & (df["close_pos"] > 0.60)
        & (df["body_pct"] > 0.14)
        & (df["upper_shadow_pct"] < 0.16)
        & (df["close"] > df["high_5_prev"] * 0.995)
    )
    buy_cond = trend_ok & reentry_ok & quality_ok

    time_exit = buy_cond.shift(6)
    take_profit = (df["ret_5"] > 0.075) | (df["close"] > df["k_upper"] * 1.015)
    stop_loss = (
        (df["close"] < df["k_mid"])
        | (df["close"] < df["ema_20"] * 0.995)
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
