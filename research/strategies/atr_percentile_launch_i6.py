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
    portfolio_num_i=6,
)

build_time_ok = build_time_ok_factory(
    index_code="399001.SZ",
    style="low_vol_uptrend",
    slow=55,
    volatility_window=20,
    volatility_cap=0.035,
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
    df["atr_14"] = compute_ATR(df["high"], df["low"], df["close"], period=14)
    df["atr_pct"] = df["atr_14"] / df["close"]
    df["atr_p35"] = df["atr_pct"].rolling(60, min_periods=60).quantile(0.35)
    df["high_10_prev"] = df["high"].shift(1).rolling(10, min_periods=10).max()
    df["high_20_prev"] = df["high"].shift(1).rolling(20, min_periods=20).max()
    df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = df["volume"] / df["vol_ma_20"]
    df["range_pct"] = spread / df["close"]
    df["body_pct"] = body / spread
    df["upper_shadow_pct"] = upper_shadow / spread
    df["close_pos"] = (df["close"] - df["low"]) / spread


def _score(df: pd.DataFrame) -> None:
    trend = (
        0.8 * (df["ema_20"] / df["ema_50"] - 1.0).clip(lower=-0.04, upper=0.18)
        + 0.4 * df["ret_20"].clip(lower=-0.08, upper=0.35)
    )
    quiet = (1.0 - (df["atr_pct"] / df["atr_p35"]).clip(lower=0.0, upper=2.0)).clip(lower=-1.0, upper=1.0)
    launch = (
        0.9 * (df["close"] / df["high_10_prev"] - 1.0).clip(lower=-0.03, upper=0.08)
        + 0.5 * df["ret_1"].clip(lower=-0.03, upper=0.06)
    )
    bar = (
        0.4 * df["close_pos"].clip(lower=0.0, upper=1.0)
        + 0.3 * df["body_pct"].clip(lower=0.0, upper=1.0)
        - 0.4 * df["upper_shadow_pct"].clip(lower=0.0, upper=0.30)
    )
    volume = (df["vol_ratio"] - 0.9).clip(lower=-0.5, upper=2.0)
    raw_score = trend + quiet + launch + bar + 0.2 * volume
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    trend_ok = (
        (df["ema_20"] > df["ema_50"] * 1.004)
        & (df["ret_20"] > 0.04)
        & (df["close"] > df["ema_20"])
    )
    quiet_ok = (
        (df["atr_pct"] <= df["atr_p35"] * 1.05)
        & df["ret_3"].between(-0.025, 0.015)
    )
    launch_ok = (
        df["ret_1"].between(0.010, 0.050)
        & (df["close"] > df["high_10_prev"] * 1.002)
        & (df["close"] > df["high_20_prev"] * 0.990)
        & df["vol_ratio"].between(1.00, 2.40)
    )
    quality_ok = (
        df["range_pct"].between(0.020, 0.090)
        & (df["close_pos"] > 0.64)
        & (df["body_pct"] > 0.18)
        & (df["upper_shadow_pct"] < 0.16)
    )
    buy_cond = trend_ok & quiet_ok & launch_ok & quality_ok

    time_exit = buy_cond.shift(6)
    take_profit = (df["ret_5"] > 0.080) | (df["close"] > df["high_20_prev"] * 1.040)
    stop_loss = (
        (df["close"] < df["ema_20"])
        | (df["ret_3"] < -0.040)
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
