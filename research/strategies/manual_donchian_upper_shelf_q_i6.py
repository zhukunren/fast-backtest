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
    df["high_20"] = df["high"].rolling(20, min_periods=20).max()
    df["upper_gap"] = df["close"] / df["high_20"].shift(1) - 1.0
    df["shelf_std_5"] = df["close"].rolling(5, min_periods=5).std() / df["close"].rolling(5, min_periods=5).mean()
    df["ema_20"] = compute_EMA(df["close"], span=20)
    df["ema_50"] = compute_EMA(df["close"], span=50)
    df["ret_20"] = df["close"].pct_change(20)
    df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = df["volume"] / df["vol_ma_20"]


def _score(df: pd.DataFrame) -> None:
    shelf = (-df["shelf_std_5"]).clip(lower=-0.04, upper=0.0)
    hold = (-df["upper_gap"].abs()).clip(lower=-0.06, upper=0.0)
    trend = (df["ema_20"] / df["ema_50"] - 1.0).clip(lower=-0.04, upper=0.16)
    volume = df["vol_ratio"].clip(lower=0.0, upper=3.0)
    raw_score = 0.85 * shelf + 0.85 * hold + 0.55 * trend + 0.15 * volume
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    hold_ok = (
        (df["close"] > df["high_20"].shift(1) * 0.995)
        & (df["shelf_std_5"] < 0.016)
    )
    trend_ok = (
        (df["ema_20"] > df["ema_50"] * 1.003)
        & (df["ret_20"] > 0.05)
        & (df["vol_ratio"] > 0.9)
    )
    buy_cond = hold_ok & trend_ok

    time_exit = buy_cond.shift(6)
    sell_cond = (
        time_exit
        | (df["close"] < df["high_20"].shift(1) * 0.987)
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
