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
    style="band_persistence",
    band_window=18,
)


def _indicators(df: pd.DataFrame) -> None:
    spread = (df["high"] - df["low"]).replace(0, pd.NA)
    body = (df["close"] - df["open"]).abs()
    upper_shadow = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0)

    df["ema_15"] = compute_EMA(df["close"], span=15)
    df["ema_40"] = compute_EMA(df["close"], span=40)
    df["ema_80"] = compute_EMA(df["close"], span=80)
    df["high_5"] = df["high"].rolling(5, min_periods=5).max()
    df["high_15"] = df["high"].rolling(15, min_periods=15).max()
    df["low_5"] = df["low"].rolling(5, min_periods=5).min()
    df["low_15"] = df["low"].rolling(15, min_periods=15).min()
    df["step_width_5"] = df["high_5"] / df["low_5"] - 1.0
    df["base_width_15"] = df["high_15"] / df["low_15"] - 1.0
    df["compression_ratio"] = df["step_width_5"] / df["base_width_15"]
    df["ret_20"] = df["close"].pct_change(20)
    df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = df["volume"] / df["vol_ma_20"]
    df["breakout_5"] = df["close"] / df["high_5"].shift(1) - 1.0
    df["breakout_15"] = df["close"] / df["high_15"].shift(1) - 1.0
    df["close_pos"] = (df["close"] - df["low"]) / spread
    df["body_pct"] = body / spread
    df["upper_shadow_pct"] = upper_shadow / spread
    df["vol_balance"] = 1.0 - (df["vol_ratio"] - 1.30).abs() / 1.30


def _score(df: pd.DataFrame) -> None:
    compression = (1.0 - df["compression_ratio"]).clip(lower=-1.0, upper=1.0)
    breakout = (
        0.9 * df["breakout_5"].clip(lower=-0.05, upper=0.12)
        + 0.8 * df["breakout_15"].clip(lower=-0.08, upper=0.14)
    )
    trend = (
        0.7 * (df["ema_15"] / df["ema_40"] - 1.0).clip(lower=-0.08, upper=0.18)
        + 0.4 * df["ret_20"].clip(lower=-0.12, upper=0.35)
    )
    bar = (
        0.3 * df["close_pos"].clip(lower=0.0, upper=1.0)
        + 0.2 * df["body_pct"].clip(lower=0.0, upper=1.0)
        - 0.4 * df["upper_shadow_pct"].clip(lower=0.0, upper=0.40)
    )
    raw_score = compression + breakout + trend + bar + 0.2 * df["vol_balance"].clip(lower=-1.0, upper=1.0)
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    trend_ok = (
        (df["ema_15"] > df["ema_40"])
        & (df["ema_40"] > df["ema_80"])
        & (df["ret_20"] > 0.05)
    )
    compress_ok = (
        df["step_width_5"].between(0.025, 0.120)
        & (df["base_width_15"] < 0.250)
        & (df["compression_ratio"] < 0.72)
    )
    breakout_ok = (
        (df["close"] > df["high_5"].shift(1) * 1.001)
        & (df["close"] > df["high_15"].shift(1) * 0.998)
    )
    shape_ok = (
        (df["close_pos"] > 0.62)
        & (df["body_pct"] > 0.20)
        & (df["upper_shadow_pct"] < 0.20)
    )
    volume_ok = df["vol_ratio"].between(0.95, 2.20)
    buy_cond = trend_ok & compress_ok & breakout_ok & shape_ok & volume_ok

    time_exit = buy_cond.shift(4)
    stop_loss = (
        (df["close"] < df["ema_15"])
        | (df["close"] < df["low_5"] * 0.997)
        | (df["breakout_5"] < -0.030)
    )
    take_profit = df["ret_20"] > 0.18
    sell_cond = time_exit | stop_loss | take_profit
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
