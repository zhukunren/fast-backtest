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
    risk_control={
        "enable_dd": True,
        "warn_dd": -0.08,
        "danger_dd": -0.12,
        "lock_dd": -0.18,
        "dd_ratio_warning": 0.8,
        "dd_ratio_danger": 0.55,
        "dd_ratio_lock": 0.25,
    },
)

build_time_ok = build_time_ok_factory(
    index_code="399001.SZ",
    style="band_persistence",
    band_window=18,
)


def _indicators(df: pd.DataFrame) -> None:
    spread = (df["high"] - df["low"]).replace(0, pd.NA)
    body = (df["close"] - df["open"]).abs()
    df["close_pos"] = (df["close"] - df["low"]) / spread
    df["body_ratio"] = body / spread
    df["range_ratio"] = spread / df["close"]
    df["high_12"] = df["high"].rolling(12, min_periods=12).max()
    df["ema_20"] = compute_EMA(df["close"], span=20)
    df["ema_50"] = compute_EMA(df["close"], span=50)
    df["ret_10"] = df["close"].pct_change(10)
    df["ret_20"] = df["close"].pct_change(20)
    df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = df["volume"] / df["vol_ma_20"]


def _score(df: pd.DataFrame) -> None:
    close_strength = (df["close_pos"] - 0.55).clip(lower=-0.4, upper=0.4)
    conviction = df["body_ratio"].clip(lower=0.0, upper=1.0)
    breakout = (df["close"] / df["high_12"].shift(1) - 1.0).clip(lower=-0.06, upper=0.12)
    trend = (df["ema_20"] / df["ema_50"] - 1.0).clip(lower=-0.06, upper=0.16)
    volume = (df["vol_ratio"] - 1.0).clip(lower=-0.2, upper=2.5)
    raw_score = (
        0.85 * close_strength
        + 0.65 * conviction
        + 0.80 * breakout
        + 0.55 * trend
        + 0.25 * volume
    )
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    candle_ok = (
        (df["close_pos"] > 0.82)
        & (df["body_ratio"] > 0.48)
        & (df["range_ratio"] < 0.11)
    )
    breakout_ok = (df["close"] > df["high_12"].shift(1) * 1.001) & (df["ret_10"] > 0.02)
    trend_ok = (
        (df["ema_20"] > df["ema_50"] * 1.005)
        & (df["ret_20"] > 0.05)
        & (df["vol_ratio"] > 1.05)
    )
    buy_cond = candle_ok & breakout_ok & trend_ok

    time_exit = buy_cond.shift(6)
    sell_cond = (
        time_exit
        | (df["close_pos"] < 0.52)
        | (df["close"] < df["ema_20"])
        | (df["ret_20"] > 0.16)
    )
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
