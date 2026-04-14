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

def compute_ROC(series: pd.Series, period: int = 20) -> pd.Series:
    series = _to_float_series(series)
    return series.pct_change(periods=period)

STRATEGY_META = make_strategy_meta(
    use_index_timing=True,
    portfolio_num_j=1,
    portfolio_num_i=6,
)

build_time_ok = build_time_ok_factory(
    index_code="000905.SH",
    style="ma_slope",
    slow=55,
    slope_lag=5,
)


def _indicators(df: pd.DataFrame) -> None:
    spread = (df["high"] - df["low"]).replace(0, pd.NA)
    body = (df["close"] - df["open"]).abs()
    upper_shadow = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0)

    df["roc_20"] = compute_ROC(df["close"], period=20)
    df["roc_60"] = compute_ROC(df["close"], period=60)
    df["ema_10"] = compute_EMA(df["close"], span=10)
    df["ema_20"] = compute_EMA(df["close"], span=20)
    df["ema_50"] = compute_EMA(df["close"], span=50)
    df["ret_1"] = df["close"].pct_change(1)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(5)
    df["pullback"] = df["close"] / df["ema_20"] - 1.0
    df["high_3_prev"] = df["high"].shift(1).rolling(3, min_periods=3).max()
    df["high_10_prev"] = df["high"].shift(1).rolling(10, min_periods=10).max()
    df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = df["volume"] / df["vol_ma_20"]
    df["range_pct"] = spread / df["close"]
    df["body_pct"] = body / spread
    df["upper_shadow_pct"] = upper_shadow / spread
    df["close_pos"] = (df["close"] - df["low"]) / spread


def _score(df: pd.DataFrame) -> None:
    leader = (
        0.8 * (df["roc_20"] / 100.0).clip(lower=-0.10, upper=0.35)
        + 0.6 * (df["roc_60"] / 100.0).clip(lower=-0.10, upper=0.70)
    )
    shelf = -df["pullback"].abs().clip(lower=0.0, upper=0.050)
    restart = (
        0.8 * (df["close"] / df["high_3_prev"] - 1.0).clip(lower=-0.03, upper=0.08)
        + 0.4 * (df["close"] / df["high_10_prev"] - 1.0).clip(lower=-0.05, upper=0.10)
    )
    bar = (
        0.4 * df["close_pos"].clip(lower=0.0, upper=1.0)
        + 0.3 * df["body_pct"].clip(lower=0.0, upper=1.0)
        - 0.4 * df["upper_shadow_pct"].clip(lower=0.0, upper=0.30)
    )
    volume = (1.0 - (df["vol_ratio"] - 1.10).abs() / 1.10).clip(lower=-1.0, upper=1.0)
    raw_score = leader + 0.7 * shelf + restart + bar + 0.2 * volume
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    leader_ok = (
        (df["ema_10"] > df["ema_20"])
        & (df["ema_20"] > df["ema_50"])
        & (df["roc_20"] > 12.0)
        & (df["roc_20"] < 30.0)
        & (df["roc_60"] > 18.0)
    )
    shelf_ok = (
        df["pullback"].between(-0.012, 0.020)
        & df["ret_3"].between(-0.020, 0.030)
        & df["range_pct"].between(0.018, 0.075)
        & df["vol_ratio"].between(0.85, 1.80)
    )
    restart_ok = (
        (df["close"] > df["high_3_prev"] * 1.001)
        & (df["close"] > df["high_10_prev"] * 0.985)
    )
    quality_ok = (
        (df["close_pos"] > 0.64)
        & (df["body_pct"] > 0.18)
        & (df["upper_shadow_pct"] < 0.16)
        & (df["ret_5"] > -0.01)
    )
    buy_cond = leader_ok & shelf_ok & restart_ok & quality_ok

    time_exit = buy_cond.shift(6)
    take_profit = (df["ret_5"] > 0.080) | (df["close"] > df["high_10_prev"] * 1.045)
    stop_loss = (
        (df["close"] < df["ema_20"])
        | (df["roc_20"] < 8.0)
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
