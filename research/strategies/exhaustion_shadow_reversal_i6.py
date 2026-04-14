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
    index_code="399006.SZ",
    style="dual_momentum",
    momentum_short=10,
    momentum_long=20,
)


def _indicators(df: pd.DataFrame) -> None:
    spread = (df["high"] - df["low"]).replace(0, pd.NA)
    body = (df["close"] - df["open"]).abs()
    lower_shadow = (df[["open", "close"]].min(axis=1) - df["low"]).clip(lower=0)
    upper_shadow = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0)

    df["ema_20"] = compute_EMA(df["close"], span=20)
    df["ema_60"] = compute_EMA(df["close"], span=60)
    df["ret_1"] = df["close"].pct_change(1)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_20"] = df["close"].pct_change(20)
    df["ret_60"] = df["close"].pct_change(60)
    df["range_pct"] = (df["high"] - df["low"]) / df["close"]
    df["body_pct"] = body / spread
    df["lower_shadow_pct"] = lower_shadow / spread
    df["upper_shadow_pct"] = upper_shadow / spread
    df["close_pos"] = (df["close"] - df["low"]) / spread
    df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = df["volume"] / df["vol_ma_20"]
    df["rsi_6"] = compute_RSI(df["close"], period=6)
    df["rsi_14"] = compute_RSI(df["close"], period=14)
    df["ma_20"] = df["close"].rolling(20, min_periods=20).mean()
    df["std_20"] = df["close"].rolling(20, min_periods=20).std()
    df["zscore_20"] = (df["close"] - df["ma_20"]) / df["std_20"]
    df["distance_20"] = df["close"] / df["ema_20"] - 1.0
    df["vol_balance"] = 1.0 - (df["vol_ratio"] - 1.7).abs() / 1.7


def _score(df: pd.DataFrame) -> None:
    z_boost = (-df["zscore_20"]).clip(lower=0.0, upper=3.0)
    pullback = (-df["ret_1"]).clip(lower=0.0, upper=0.10)
    shadow = df["lower_shadow_pct"].clip(lower=0.0, upper=0.50)
    close_strength = df["close_pos"].clip(lower=0.0, upper=1.0)
    vol_balance = df["vol_balance"].clip(lower=-1.0, upper=1.0)
    trend = (df["ema_20"] / df["ema_60"] - 1.0).clip(lower=-0.12, upper=0.15)
    range_penalty = df["range_pct"].clip(lower=0.0, upper=0.18)
    upper_penalty = df["upper_shadow_pct"].clip(lower=0.0, upper=0.40)
    raw_score = (
        0.8 * z_boost
        + 0.5 * pullback
        + 0.4 * shadow
        + 0.3 * close_strength
        + 0.2 * vol_balance
        + 0.2 * trend
        - 0.5 * upper_penalty
        - 0.2 * range_penalty
    )
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    trend_ok = (
        (df["ema_20"] > df["ema_60"] * 0.985)
        & (df["ret_60"] > -0.02)
    )
    shock_ok = (
        (df["ret_1"] < -0.025)
        & (df["ret_1"] > -0.070)
        & df["range_pct"].between(0.020, 0.140)
        & df["vol_ratio"].between(1.15, 3.20)
    )
    oversold_ok = (
        (df["zscore_20"] < -0.55)
        | (df["rsi_14"] < 44.0)
        | (df["rsi_6"] < 35.0)
    )
    recovery_ok = (
        (df["close_pos"] > 0.52)
        & (df["lower_shadow_pct"] > 0.10)
        & (df["upper_shadow_pct"] < 0.22)
        & (df["body_pct"] > 0.15)
    )
    support_ok = (
        (df["distance_20"] > -0.035)
        & (df["close"] > df["ema_20"] * 0.97)
        & (df["ret_3"] > -0.10)
    )
    buy_cond = trend_ok & shock_ok & oversold_ok & recovery_ok & support_ok

    time_exit = buy_cond.shift(3)
    take_profit = (
        (df["ret_1"] > 0.015)
        | (df["ret_3"] > 0.030)
        | (df["zscore_20"] > -0.10)
    )
    stop_loss = (
        (df["close"] < df["ema_20"] * 0.985)
        | (df["ret_1"] < -0.055)
        | (df["close_pos"] < 0.35)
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
