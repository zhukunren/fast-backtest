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
    portfolio_num_i=6,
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

    df["prev_close"] = df["close"].shift(1)
    df["gap_pct"] = df["open"] / df["prev_close"] - 1.0
    df["close_change"] = df["close"] / df["prev_close"] - 1.0
    df["ema_20"] = compute_EMA(df["close"], span=20)
    df["ema_50"] = compute_EMA(df["close"], span=50)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_20"] = df["close"].pct_change(20)
    df["high_5"] = df["high"].rolling(5, min_periods=5).max()
    df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = df["volume"] / df["vol_ma_20"]
    df["range_pct"] = spread / df["close"]
    df["body_pct"] = body / spread
    df["upper_shadow_pct"] = upper_shadow / spread
    df["close_pos"] = (df["close"] - df["low"]) / spread
    df["pivot_fill"] = df["close"] / df["high"].shift(1) - 1.0


def _score(df: pd.DataFrame) -> None:
    trend = (
        0.8 * (df["ema_20"] / df["ema_50"] - 1.0).clip(lower=-0.05, upper=0.18)
        + 0.4 * df["ret_20"].clip(lower=-0.08, upper=0.35)
    )
    gap_quality = (
        0.8 * df["gap_pct"].shift(1).clip(lower=-0.01, upper=0.08)
        + 0.7 * (-(df["close_change"]).abs()).clip(lower=-0.04, upper=0.0)
    )
    shelf = (
        0.5 * df["close_pos"].clip(lower=0.0, upper=1.0)
        + 0.3 * df["body_pct"].clip(lower=0.0, upper=1.0)
        - 0.4 * df["upper_shadow_pct"].clip(lower=0.0, upper=0.30)
    )
    volume = (1.0 - (df["vol_ratio"] - 1.0).abs() / 1.0).clip(lower=-1.0, upper=1.0)
    raw_score = trend + gap_quality + shelf + 0.2 * volume
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    trend_ok = (
        (df["ema_20"] > df["ema_50"] * 1.004)
        & (df["ret_20"] > 0.05)
    )
    gap_day_ok = (
        df["gap_pct"].shift(1).between(0.018, 0.060)
        & (df["close_change"].shift(1) > 0.012)
        & (df["close_pos"].shift(1) > 0.60)
    )
    shelf_ok = (
        df["close_change"].between(-0.012, 0.018)
        & (df["low"] > df["low"].shift(1) * 0.992)
        & (df["close"] > df["close"].shift(1) * 0.992)
        & (df["close"] > df["high"].shift(1) * 0.995)
    )
    quality_ok = (
        df["vol_ratio"].between(0.70, 1.60)
        & df["range_pct"].between(0.015, 0.075)
        & (df["close_pos"] > 0.55)
        & (df["body_pct"] > 0.10)
        & (df["upper_shadow_pct"] < 0.18)
    )
    buy_cond = trend_ok & gap_day_ok & shelf_ok & quality_ok

    time_exit = buy_cond.shift(5)
    take_profit = (df["ret_3"] > 0.055) | (df["close"] > df["high_5"].shift(1) * 1.020)
    stop_loss = (
        (df["close"] < df["ema_20"])
        | (df["close"] < df["low"].shift(1) * 0.995)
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
