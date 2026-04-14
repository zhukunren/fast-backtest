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

STRATEGY_META = make_strategy_meta(
    use_index_timing=True,
    portfolio_num_j=1,
    portfolio_num_i=6,
    risk_control={
        "enable_dd": bool_env("SSB_ENABLE_DD", False),
        "warn_dd": float_env("SSB_WARN_DD", -0.08),
        "danger_dd": float_env("SSB_DANGER_DD", -0.12),
        "lock_dd": float_env("SSB_LOCK_DD", -0.18),
        "dd_ratio_warning": float_env("SSB_DD_RATIO_WARNING", 0.8),
        "dd_ratio_danger": float_env("SSB_DD_RATIO_DANGER", 0.55),
        "dd_ratio_lock": float_env("SSB_DD_RATIO_LOCK", 0.25),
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
    step = (-df["step_width"]).clip(lower=-0.25, upper=0.0)
    local_break = (df["close"] / df["high_5"].shift(1) - 1.0).clip(lower=-0.1, upper=0.12)
    swing_break = (df["close"] / df["high_15"].shift(1) - 1.0).clip(lower=-0.12, upper=0.15)
    trend = df["ret_20"].clip(lower=-0.15, upper=0.35)
    raw_score = 0.6 * step + 0.8 * local_break + 0.7 * swing_break + 0.4 * trend
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    trend_ok = (
        (df["ema_15"] > df["ema_40"] * float_env("SSB_EMA_GAP_MULT", 1.0))
        & (df["ret_20"] > float_env("SSB_RET20_MIN", 0.03))
    )
    shelf_ok = (
        (df["step_width"] > float_env("SSB_STEP_MIN", 0.03))
        & (df["step_width"] < float_env("SSB_STEP_MAX", 0.18))
    )
    local_ok = df["close"] > df["high_5"].shift(1) * float_env("SSB_LOCAL_MULT", 1.0)
    swing_ok = df["close"] > df["high_15"].shift(1) * float_env("SSB_SWING_MULT", 0.995)
    volume_ok = df["vol_ratio"] > float_env("SSB_VOL_RATIO_MIN", 0.95)
    buy_cond = trend_ok & shelf_ok & local_ok & swing_ok & volume_ok

    time_exit = buy_cond.shift(int_env("SSB_HOLD_DAYS", 0)) if int_env("SSB_HOLD_DAYS", 0) > 0 else False
    sell_cond = (
        time_exit
        | (df["close"] < df["low_5"] * float_env("SSB_EXIT_LOW5_MULT", 1.0))
        | (df["close"] < df["ema_15"] * float_env("SSB_EXIT_EMA15_MULT", 1.0))
        | (df["ret_20"] > float_env("SSB_TP_RET20", 0.22))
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


