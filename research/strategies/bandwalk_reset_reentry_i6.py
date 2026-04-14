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

def compute_Bollinger_Bands(
    series: pd.Series,
    period: int = 20,
    num_std: float = 2.0,
) -> tuple[pd.Series, pd.Series, pd.Series]:
    series = _to_float_series(series)
    mid = series.rolling(window=period, min_periods=period).mean()
    std = series.rolling(window=period, min_periods=period).std(ddof=0)
    upper = mid + float(num_std) * std
    lower = mid - float(num_std) * std
    return upper, mid, lower

STRATEGY_META = make_strategy_meta(
    use_index_timing=True,
    portfolio_num_j=1,
    portfolio_num_i=6,
)

build_time_ok = build_time_ok_factory(
    index_code="399001.SZ",
    style="band_persistence",
    band_window=20,
)


def _indicators(df: pd.DataFrame) -> None:
    upper, mid, lower = compute_Bollinger_Bands(df["close"], period=20, num_std=2.0)
    spread = (df["high"] - df["low"]).replace(0, pd.NA)
    body = (df["close"] - df["open"]).abs()
    upper_shadow = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0)

    df["upper_band"] = upper
    df["mid_band"] = mid
    df["lower_band"] = lower
    df["ema_20"] = compute_EMA(df["close"], span=20)
    df["ema_50"] = compute_EMA(df["close"], span=50)
    df["ret_1"] = df["close"].pct_change(1)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_20"] = df["close"].pct_change(20)
    df["ret_60"] = df["close"].pct_change(60)
    df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = df["volume"] / df["vol_ma_20"]
    df["range_pct"] = spread / df["close"]
    df["body_pct"] = body / spread
    df["upper_shadow_pct"] = upper_shadow / spread
    df["close_pos"] = (df["close"] - df["low"]) / spread
    df["upper_gap"] = df["close"] / df["upper_band"] - 1.0
    df["mid_gap"] = df["close"] / df["mid_band"] - 1.0
    df["bandwalk_hits_6"] = (df["close"] > df["upper_band"] * 0.995).rolling(6, min_periods=6).sum()


def _score(df: pd.DataFrame) -> None:
    trend = (
        0.8 * (df["ema_20"] / df["ema_50"] - 1.0).clip(lower=-0.04, upper=0.18)
        + 0.5 * df["ret_60"].clip(lower=-0.08, upper=0.60)
    )
    history = (df["bandwalk_hits_6"] / 6.0).clip(lower=0.0, upper=1.0)
    zone_fit = -(df["mid_gap"] - 0.025).abs().clip(lower=0.0, upper=0.080)
    bar = (
        0.5 * df["close_pos"].clip(lower=0.0, upper=1.0)
        + 0.3 * df["body_pct"].clip(lower=0.0, upper=1.0)
        - 0.5 * df["upper_shadow_pct"].clip(lower=0.0, upper=0.35)
    )
    vol_balance = (1.0 - (df["vol_ratio"] - 1.05).abs() / 1.05).clip(lower=-1.0, upper=1.0)
    raw_score = trend + 0.7 * history + 0.7 * zone_fit + bar + 0.25 * vol_balance
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    trend_ok = (
        (df["ema_20"] > df["ema_50"] * 1.006)
        & (df["ret_60"] > 0.08)
        & (df["ret_20"] > 0.04)
    )
    history_ok = df["bandwalk_hits_6"].shift(1) >= 2
    reset_ok = (
        (df["close"] > df["mid_band"] * 1.01)
        & (df["close"] < df["upper_band"] * 1.015)
        & (df["low"] <= df["ema_20"] * 1.01)
        & df["ret_1"].between(-0.025, 0.020)
        & (df["ret_3"] > -0.035)
    )
    quality_ok = (
        df["vol_ratio"].between(0.75, 1.65)
        & df["range_pct"].between(0.020, 0.085)
        & (df["close_pos"] > 0.58)
        & (df["body_pct"] > 0.12)
        & (df["upper_shadow_pct"] < 0.18)
    )
    buy_cond = trend_ok & history_ok & reset_ok & quality_ok

    time_exit = buy_cond.shift(6)
    take_profit = (df["close"] > df["upper_band"] * 1.035) | (df["ret_5"] > 0.070)
    stop_loss = (
        (df["close"] < df["mid_band"] * 0.995)
        | (df["ret_3"] < -0.050)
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
