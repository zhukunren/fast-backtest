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
    portfolio_num_i=10,
)

build_time_ok = build_time_ok_factory(
    index_code="399006.SZ",
    style="dual_momentum",
    momentum_short=8,
    momentum_long=20,
)


def _indicators(df: pd.DataFrame) -> None:
    spread = (df["high"] - df["low"]).replace(0, pd.NA)
    body = (df["close"] - df["open"]).abs()
    upper_shadow = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0)

    df["rsi_6"] = compute_RSI(df["close"], period=6)
    df["rsi_14"] = compute_RSI(df["close"], period=14)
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
    df["rsi_gap"] = df["rsi_6"] - df["rsi_14"]


def _score(df: pd.DataFrame) -> None:
    trend = (
        0.6 * (df["ema_20"] / df["ema_50"] - 1.0).clip(lower=-0.05, upper=0.16)
        + 0.4 * df["ret_60"].clip(lower=-0.08, upper=0.45)
    )
    stack = (
        0.8 * (df["rsi_6"] / 100.0).clip(lower=0.0, upper=0.9)
        + 0.6 * (df["rsi_14"] / 100.0).clip(lower=0.0, upper=0.9)
        + 0.4 * (df["rsi_gap"] / 100.0).clip(lower=-0.20, upper=0.30)
    )
    setup = -df["pullback"].abs().clip(lower=0.0, upper=0.050)
    trigger = (df["close"] / df["high_3_prev"] - 1.0).clip(lower=-0.03, upper=0.06)
    bar = (
        0.3 * df["close_pos"].clip(lower=0.0, upper=1.0)
        + 0.2 * df["body_pct"].clip(lower=0.0, upper=1.0)
        - 0.3 * df["upper_shadow_pct"].clip(lower=0.0, upper=0.30)
    )
    raw_score = trend + stack + 0.6 * setup + trigger + bar
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    trend_ok = (
        (df["ema_20"] > df["ema_50"] * 1.002)
        & (df["ret_20"] > 0.02)
        & (df["ret_60"] > 0.04)
    )
    stack_ok = (
        (df["rsi_6"] > df["rsi_14"])
        & df["rsi_6"].between(56.0, 76.0)
        & df["rsi_14"].between(52.0, 68.0)
        & (df["rsi_gap"] > 2.0)
    )
    setup_ok = (
        df["pullback"].between(-0.018, 0.015)
        & df["ret_3"].between(-0.020, 0.025)
        & (df["close"] > df["ema_20"] * 0.998)
        & (df["close"] > df["high_3_prev"] * 0.999)
    )
    quality_ok = (
        df["vol_ratio"].between(0.80, 1.80)
        & df["range_pct"].between(0.018, 0.080)
        & (df["close_pos"] > 0.58)
        & (df["body_pct"] > 0.12)
        & (df["upper_shadow_pct"] < 0.18)
    )
    buy_cond = trend_ok & stack_ok & setup_ok & quality_ok

    time_exit = buy_cond.shift(6)
    take_profit = (df["ret_5"] > 0.075) | (df["rsi_6"] > 82.0)
    stop_loss = (
        (df["close"] < df["ema_20"])
        | (df["rsi_6"] < df["rsi_14"])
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
