from __future__ import annotations

import pandas as pd

from research.common.style_common import bool_env, float_env, int_env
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
        "enable_dd": bool_env("BUH_ENABLE_DD", False),
        "warn_dd": float_env("BUH_WARN_DD", -0.08),
        "danger_dd": float_env("BUH_DANGER_DD", -0.12),
        "lock_dd": float_env("BUH_LOCK_DD", -0.18),
        "dd_ratio_warning": float_env("BUH_DD_RATIO_WARNING", 0.8),
        "dd_ratio_danger": float_env("BUH_DD_RATIO_DANGER", 0.55),
        "dd_ratio_lock": float_env("BUH_DD_RATIO_LOCK", 0.25),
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
    hold = (-df["hold_gap"].abs()).clip(lower=-0.08, upper=0.0)
    trend = (df["ema_20"] / df["ema_50"] - 1.0).clip(lower=-0.08, upper=0.18)
    momentum = df["ret_20"].clip(lower=-0.15, upper=0.35)
    volume = df["vol_ratio"].clip(lower=0.0, upper=3.0)
    raw_score = 0.8 * hold + 0.7 * trend + 0.4 * momentum + 0.2 * volume
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    trend_ok = (
        (df["ema_20"] > df["ema_50"] * float_env("BUH_EMA_GAP_MULT", 1.0))
        & (df["ret_20"] > float_env("BUH_RET20_MIN", 0.03))
    )
    hold_ok = (
        (df["close"] > df["upper_band"].shift(1) * float_env("BUH_UPPER_MULT", 1.0))
        & (df["hold_gap"].abs() < float_env("BUH_HOLD_GAP_ABS_MAX", 0.06))
        & (df["vol_ratio"] > float_env("BUH_VOL_RATIO_MIN", 0.9))
    )
    buy_cond = trend_ok & hold_ok

    time_exit = buy_cond.shift(int_env("BUH_HOLD_DAYS", 0)) if int_env("BUH_HOLD_DAYS", 0) > 0 else False
    sell_cond = (
        time_exit
        | (df["close"] < df["mid_band"] * float_env("BUH_EXIT_MID_MULT", 1.0))
        | (df["close"] < df["ema_20"] * float_env("BUH_EXIT_EMA20_MULT", 1.0))
        | (df["ret_20"] > float_env("BUH_TP_RET20", 0.22))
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


