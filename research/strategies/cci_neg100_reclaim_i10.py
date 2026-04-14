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

def compute_CCI(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    period: int = 20,
) -> pd.Series:
    high = _to_float_series(high)
    low = _to_float_series(low)
    close = _to_float_series(close)
    typical_price = (high + low + close) / 3.0
    mean_tp = typical_price.rolling(window=period, min_periods=period).mean()
    mean_deviation = typical_price.rolling(window=period, min_periods=period).apply(
        lambda values: float(abs(values - values.mean()).mean()),
        raw=True,
    )
    denominator = (0.015 * mean_deviation).mask(mean_deviation == 0.0)
    return (typical_price - mean_tp) / denominator

STRATEGY_META = make_strategy_meta(
    use_index_timing=True,
    portfolio_num_j=1,
    portfolio_num_i=10,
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
    upper_shadow = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0)

    df["cci_20"] = compute_CCI(df["high"], df["low"], df["close"], period=20)
    df["ema_10"] = compute_EMA(df["close"], span=10)
    df["ema_20"] = compute_EMA(df["close"], span=20)
    df["ema_50"] = compute_EMA(df["close"], span=50)
    df["ret_1"] = df["close"].pct_change(1)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_20"] = df["close"].pct_change(20)
    df["ret_60"] = df["close"].pct_change(60)
    df["pullback"] = df["close"] / df["ema_20"] - 1.0
    df["high_3_prev"] = df["high"].shift(1).rolling(3, min_periods=3).max()
    df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = df["volume"] / df["vol_ma_20"]
    df["range_pct"] = spread / df["close"]
    df["body_pct"] = body / spread
    df["upper_shadow_pct"] = upper_shadow / spread
    df["close_pos"] = (df["close"] - df["low"]) / spread
    df["cci_low_8"] = df["cci_20"].shift(1).rolling(8, min_periods=8).min()
    df["cci_rebound_2"] = df["cci_20"] - df["cci_20"].shift(2)


def _score(df: pd.DataFrame) -> None:
    trend = (
        0.6 * (df["ema_20"] / df["ema_50"] - 1.0).clip(lower=-0.05, upper=0.16)
        + 0.4 * df["ret_60"].clip(lower=-0.10, upper=0.45)
    )
    reclaim = (
        0.8 * (df["cci_rebound_2"] / 200.0).clip(lower=-0.50, upper=0.80)
        + 0.5 * (df["cci_20"] / 200.0).clip(lower=-0.50, upper=0.60)
    )
    setup = -df["pullback"].abs().clip(lower=0.0, upper=0.050)
    trigger = (df["close"] / df["high_3_prev"] - 1.0).clip(lower=-0.03, upper=0.06)
    bar = (
        0.4 * df["close_pos"].clip(lower=0.0, upper=1.0)
        + 0.2 * df["body_pct"].clip(lower=0.0, upper=1.0)
        - 0.3 * df["upper_shadow_pct"].clip(lower=0.0, upper=0.30)
    )
    raw_score = trend + reclaim + 0.7 * setup + trigger + bar
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    trend_ok = (
        (df["ema_10"] > df["ema_20"] * 0.998)
        & (df["ema_20"] > df["ema_50"] * 0.995)
        & (df["ret_60"] > 0.0)
    )
    oversold_ok = (
        (df["cci_low_8"] < -100.0)
        & df["cci_20"].between(-25.0, 90.0)
        & (df["cci_rebound_2"] > 40.0)
    )
    reclaim_ok = (
        df["pullback"].between(-0.022, 0.015)
        & df["ret_3"].between(-0.040, 0.020)
        & (df["close"] > df["ema_20"] * 0.998)
        & (df["close"] > df["high_3_prev"] * 1.001)
    )
    quality_ok = (
        df["vol_ratio"].between(0.85, 2.10)
        & df["range_pct"].between(0.022, 0.100)
        & (df["close_pos"] > 0.60)
        & (df["body_pct"] > 0.14)
        & (df["upper_shadow_pct"] < 0.18)
    )
    buy_cond = trend_ok & oversold_ok & reclaim_ok & quality_ok

    time_exit = buy_cond.shift(5)
    take_profit = (df["ret_5"] > 0.075) | (df["cci_20"] > 130.0)
    stop_loss = (
        (df["close"] < df["ema_20"])
        | (df["cci_20"] < -40.0)
        | (df["ret_3"] < -0.045)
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
