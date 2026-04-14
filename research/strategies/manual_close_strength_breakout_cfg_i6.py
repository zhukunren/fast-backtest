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
        "enable_dd": bool_env("CSB_ENABLE_DD", False),
        "warn_dd": float_env("CSB_WARN_DD", -0.08),
        "danger_dd": float_env("CSB_DANGER_DD", -0.12),
        "lock_dd": float_env("CSB_LOCK_DD", -0.18),
        "dd_ratio_warning": float_env("CSB_DD_RATIO_WARNING", 0.8),
        "dd_ratio_danger": float_env("CSB_DD_RATIO_DANGER", 0.55),
        "dd_ratio_lock": float_env("CSB_DD_RATIO_LOCK", 0.25),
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
    df["high_12"] = df["high"].rolling(12, min_periods=12).max()
    df["ema_20"] = compute_EMA(df["close"], span=20)
    df["ema_50"] = compute_EMA(df["close"], span=50)
    df["ret_20"] = df["close"].pct_change(20)
    df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = df["volume"] / df["vol_ma_20"]


def _score(df: pd.DataFrame) -> None:
    close_strength = (df["close_pos"] - 0.5).clip(lower=-0.5, upper=0.5)
    conviction = df["body_ratio"].clip(lower=0.0, upper=1.0)
    breakout = (df["close"] / df["high_12"].shift(1) - 1.0).clip(lower=-0.1, upper=0.15)
    trend = (df["ema_20"] / df["ema_50"] - 1.0).clip(lower=-0.08, upper=0.18)
    raw_score = (
        0.7 * close_strength
        + 0.6 * conviction
        + 0.7 * breakout
        + 0.5 * trend
    )
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    candle_ok = (
        (df["close_pos"] > float_env("CSB_CLOSE_POS_MIN", 0.78))
        & (df["body_ratio"] > float_env("CSB_BODY_RATIO_MIN", 0.45))
    )
    breakout_ok = df["close"] > df["high_12"].shift(1) * float_env("CSB_BREAKOUT_MULT", 1.0)
    trend_ok = (
        (df["ema_20"] > df["ema_50"] * float_env("CSB_EMA_GAP_MULT", 1.0))
        & (df["ret_20"] > float_env("CSB_RET20_MIN", 0.03))
    )
    volume_ok = df["vol_ratio"] > float_env("CSB_VOL_RATIO_MIN", 1.0)
    buy_cond = candle_ok & breakout_ok & trend_ok & volume_ok

    time_exit = buy_cond.shift(int_env("CSB_HOLD_DAYS", 0)) if int_env("CSB_HOLD_DAYS", 0) > 0 else False
    sell_cond = (
        time_exit
        | (df["close_pos"] < float_env("CSB_EXIT_CLOSE_POS_MAX", 0.45))
        | (df["close"] < df["ema_20"] * float_env("CSB_EXIT_EMA20_MULT", 1.0))
        | (df["ret_20"] > float_env("CSB_TP_RET20", 0.22))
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


