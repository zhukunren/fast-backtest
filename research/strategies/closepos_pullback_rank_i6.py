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

def compute_SMA(series: pd.Series, window: int = 20) -> pd.Series:
    series = _to_float_series(series)
    return series.rolling(window=window, min_periods=window).mean()

STRATEGY_META = make_strategy_meta(
    use_index_timing=True,
    portfolio_num_j=1,
    portfolio_num_i=6,
)

build_time_ok = build_time_ok_factory(
    index_code="399001.SZ",
    style="band_persistence",
    band_window=18,
)


def _indicators(df: pd.DataFrame) -> None:
    spread = (df["high"] - df["low"]).replace(0, pd.NA)
    body = (df["close"] - df["open"]).abs()
    lower_shadow = (df[["open", "close"]].min(axis=1) - df["low"]).clip(lower=0)
    upper_shadow = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0)

    df["sma_20"] = compute_SMA(df["close"], window=20)
    df["sma_60"] = compute_SMA(df["close"], window=60)
    df["sma_120"] = compute_SMA(df["close"], window=120)
    df["ret_1"] = df["close"].pct_change(1)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_20"] = df["close"].pct_change(20)
    df["ret_60"] = df["close"].pct_change(60)
    df["distance_20"] = df["close"] / df["sma_20"] - 1.0
    df["range_pct"] = (df["high"] - df["low"]) / df["close"]
    df["body_pct"] = body / spread
    df["lower_shadow_pct"] = lower_shadow / spread
    df["upper_shadow_pct"] = upper_shadow / spread
    df["close_pos"] = (df["close"] - df["low"]) / spread
    df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = df["volume"] / df["vol_ma_20"]
    df["ma_stack"] = (
        df["sma_20"] / df["sma_60"] - 1.0
        + df["sma_60"] / df["sma_120"] - 1.0
    )


def _score(df: pd.DataFrame) -> None:
    trend = (
        0.7 * df["ret_60"].clip(lower=-0.12, upper=0.70)
        + 0.6 * df["ma_stack"].clip(lower=-0.08, upper=0.20)
    )
    repair_bar = (
        0.9 * df["close_pos"].clip(lower=0.0, upper=1.0)
        + 0.5 * df["body_pct"].clip(lower=0.0, upper=1.0)
        - 0.7 * df["upper_shadow_pct"].clip(lower=0.0, upper=0.40)
    )
    pullback_fit = -(
        df["distance_20"] + 0.003
    ).abs().clip(lower=0.0, upper=0.040)
    vol_balance = (1.0 - (df["vol_ratio"] - 1.5).abs() / 1.5).clip(lower=-1.0, upper=1.0)
    raw_score = trend + repair_bar + 0.5 * pullback_fit + 0.2 * vol_balance
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    trend_ok = (
        (df["sma_20"] > df["sma_60"])
        & (df["sma_60"] > df["sma_120"])
        & (df["ret_60"] > 0.05)
        & (df["ret_20"] > 0.02)
    )
    pullback_ok = (
        (df["ret_1"] < -0.015)
        & (df["ret_1"] > -0.045)
        & (df["ret_3"] > -0.08)
        & df["distance_20"].between(-0.020, 0.015)
    )
    recovery_ok = (
        (df["close_pos"] > 0.72)
        & (df["body_pct"] > 0.25)
        & (df["upper_shadow_pct"] < 0.12)
    )
    liquidity_ok = (
        df["vol_ratio"].between(1.05, 2.60)
        & df["range_pct"].between(0.035, 0.110)
    )
    support_ok = (
        (df["low"] < df["sma_20"] * 1.01)
        & (df["close"] > df["sma_20"] * 0.99)
    )
    buy_cond = trend_ok & pullback_ok & recovery_ok & liquidity_ok & support_ok

    time_exit = buy_cond.shift(4)
    take_profit = (df["ret_1"] > 0.012) | (df["ret_3"] > 0.025)
    stop_loss = (
        (df["close"] < df["sma_20"] * 0.985)
        | (df["ret_1"] < -0.042)
        | (df["close_pos"] < 0.45)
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
