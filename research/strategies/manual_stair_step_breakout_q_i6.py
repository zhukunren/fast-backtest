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
    df["ema_15"] = compute_EMA(df["close"], span=15)
    df["ema_40"] = compute_EMA(df["close"], span=40)
    df["high_5"] = df["high"].rolling(5, min_periods=5).max()
    df["high_15"] = df["high"].rolling(15, min_periods=15).max()
    df["low_5"] = df["low"].rolling(5, min_periods=5).min()
    df["step_width"] = df["high_5"] / df["low_5"] - 1.0
    df["ret_20"] = df["close"].pct_change(20)
    df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = df["volume"] / df["vol_ma_20"]


def _score(df: pd.DataFrame) -> None:
    step = (-df["step_width"]).clip(lower=-0.18, upper=0.0)
    local_break = (df["close"] / df["high_5"].shift(1) - 1.0).clip(lower=-0.06, upper=0.10)
    swing_break = (df["close"] / df["high_15"].shift(1) - 1.0).clip(lower=-0.10, upper=0.12)
    trend = df["ret_20"].clip(lower=-0.10, upper=0.30)
    raw_score = 0.70 * step + 0.90 * local_break + 0.80 * swing_break + 0.45 * trend
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    trend_ok = (df["ema_15"] > df["ema_40"] * 1.003) & (df["ret_20"] > 0.05)
    shelf_ok = (df["step_width"] < 0.16) & (df["step_width"] > 0.03)
    local_ok = df["close"] > df["high_5"].shift(1) * 1.001
    swing_ok = df["close"] > df["high_15"].shift(1) * 0.998
    buy_cond = trend_ok & shelf_ok & local_ok & swing_ok & (df["vol_ratio"] > 1.0)

    time_exit = buy_cond.shift(6)
    sell_cond = (
        time_exit
        | (df["close"] < df["ema_15"])
        | (df["close"] < df["low_5"] * 0.997)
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
