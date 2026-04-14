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

def compute_MFI(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    volume: pd.Series,
    period: int = 14,
) -> pd.Series:
    high = _to_float_series(high)
    low = _to_float_series(low)
    close = _to_float_series(close)
    volume = _to_float_series(volume)
    typical_price = (high + low + close) / 3.0
    money_flow = typical_price * volume
    price_diff = typical_price.diff()
    positive_flow = money_flow.where(price_diff > 0.0, 0.0)
    negative_flow = money_flow.where(price_diff < 0.0, 0.0).abs()
    positive_sum = positive_flow.rolling(window=period, min_periods=period).sum()
    negative_sum = negative_flow.rolling(window=period, min_periods=period).sum()
    money_ratio = positive_sum / negative_sum.mask(negative_sum == 0.0)
    return 100.0 - (100.0 / (1.0 + money_ratio))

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

    df["mfi_14"] = compute_MFI(df["high"], df["low"], df["close"], df["volume"], period=14)
    df["ema_20"] = compute_EMA(df["close"], span=20)
    df["ema_50"] = compute_EMA(df["close"], span=50)
    df["ret_1"] = df["close"].pct_change(1)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_20"] = df["close"].pct_change(20)
    df["ret_60"] = df["close"].pct_change(60)
    df["pullback"] = df["close"] / df["ema_20"] - 1.0
    df["high_5_prev"] = df["high"].shift(1).rolling(5, min_periods=5).max()
    df["high_15_prev"] = df["high"].shift(1).rolling(15, min_periods=15).max()
    df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = df["volume"] / df["vol_ma_20"]
    df["range_pct"] = spread / df["close"]
    df["body_pct"] = body / spread
    df["upper_shadow_pct"] = upper_shadow / spread
    df["close_pos"] = (df["close"] - df["low"]) / spread
    df["mfi_hot_8"] = df["mfi_14"].shift(1).rolling(8, min_periods=8).max()
    df["mfi_turn_2"] = df["mfi_14"] - df["mfi_14"].shift(2)


def _score(df: pd.DataFrame) -> None:
    trend = (
        0.7 * (df["ema_20"] / df["ema_50"] - 1.0).clip(lower=-0.05, upper=0.18)
        + 0.5 * df["ret_60"].clip(lower=-0.08, upper=0.60)
    )
    cool_fit = -((df["mfi_14"] - 66.0).abs() / 100.0).clip(lower=0.0, upper=0.35)
    hot_reset = ((df["mfi_hot_8"] - df["mfi_14"]) / 100.0).clip(lower=0.0, upper=0.30)
    breakout = (
        0.8 * (df["close"] / df["high_5_prev"] - 1.0).clip(lower=-0.03, upper=0.08)
        + 0.3 * df["ret_1"].clip(lower=-0.02, upper=0.05)
    )
    bar = (
        0.4 * df["close_pos"].clip(lower=0.0, upper=1.0)
        + 0.3 * df["body_pct"].clip(lower=0.0, upper=1.0)
        - 0.4 * df["upper_shadow_pct"].clip(lower=0.0, upper=0.30)
    )
    raw_score = trend + cool_fit + hot_reset + breakout + bar
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    trend_ok = (
        (df["ema_20"] > df["ema_50"] * 1.004)
        & (df["ret_20"] > 0.04)
        & (df["ret_60"] > 0.06)
    )
    cooling_ok = (
        (df["mfi_hot_8"] > 78.0)
        & df["mfi_14"].between(56.0, 74.0)
        & (df["mfi_turn_2"] > 0.0)
    )
    platform_ok = (
        df["pullback"].between(-0.016, 0.015)
        & df["ret_3"].between(-0.025, 0.020)
        & df["vol_ratio"].between(0.75, 1.70)
        & df["range_pct"].between(0.018, 0.080)
    )
    breakout_ok = (
        df["ret_1"].between(0.002, 0.045)
        & (df["close"] > df["high_5_prev"] * 1.001)
        & (df["close"] > df["high_15_prev"] * 0.992)
        & (df["close_pos"] > 0.62)
        & (df["body_pct"] > 0.14)
        & (df["upper_shadow_pct"] < 0.16)
    )
    buy_cond = trend_ok & cooling_ok & platform_ok & breakout_ok

    time_exit = buy_cond.shift(6)
    take_profit = (df["ret_5"] > 0.080) | (df["mfi_14"] > 82.0)
    stop_loss = (
        (df["close"] < df["ema_20"])
        | (df["mfi_14"] < 50.0)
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
