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
    band_window=20,
)


def _indicators(df: pd.DataFrame) -> None:
    upper, mid, lower = compute_Bollinger_Bands(df["close"], period=20, num_std=2.0)
    df["upper_band"] = upper
    df["mid_band"] = mid
    df["lower_band"] = lower
    df["ema_20"] = compute_EMA(df["close"], span=20)
    df["ema_50"] = compute_EMA(df["close"], span=50)
    df["hold_gap"] = df["close"] / df["upper_band"] - 1.0
    df["ret_20"] = df["close"].pct_change(20)
    df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = df["volume"] / df["vol_ma_20"]


def _score(df: pd.DataFrame) -> None:
    hold = (-df["hold_gap"].abs()).clip(lower=-0.06, upper=0.0)
    trend = (df["ema_20"] / df["ema_50"] - 1.0).clip(lower=-0.04, upper=0.16)
    momentum = df["ret_20"].clip(lower=-0.08, upper=0.28)
    volume = df["vol_ratio"].clip(lower=0.0, upper=3.0)
    raw_score = 0.95 * hold + 0.55 * trend + 0.35 * momentum + 0.15 * volume
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    trend_ok = (df["ema_20"] > df["ema_50"] * 1.003) & (df["ret_20"] > 0.05)
    hold_ok = (
        (df["close"] > df["upper_band"].shift(1) * 0.997)
        & (df["hold_gap"].abs() < 0.035)
        & (df["vol_ratio"] > 0.95)
    )
    buy_cond = trend_ok & hold_ok

    time_exit = buy_cond.shift(7)
    sell_cond = (
        time_exit
        | (df["close"] < df["mid_band"])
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
