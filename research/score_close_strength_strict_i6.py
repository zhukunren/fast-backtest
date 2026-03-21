from __future__ import annotations

import numpy as np
import pandas as pd

from research.common.style_common import bool_env, build_index_time_ok, prepare_df
from core.market_timing import (
    _should_apply_timing_in_trade_func,
    apply_timing_filter,
)
from strategies.templates.guardrails import apply_guardrails


STRATEGY_META = {
    "sort_spec": ["-score"],
    "use_index_timing": bool_env("SCS_USE_INDEX_TIMING", True),
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "risk_control": {
        "enable_nv": False,
        "enable_dd": False,
        "nv_warn": 0.9,
        "nv_danger": 0.8,
        "nv_clear": 0.5,
        "warn_dd": -0.05,
        "danger_dd": -0.08,
        "lock_dd": -0.12,
        "nv_ratio_normal": 1.0,
        "nv_ratio_warning": 0.8,
        "nv_ratio_danger": 0.5,
        "nv_ratio_clear": 0.3,
        "dd_ratio_normal": 1.0,
        "dd_ratio_warning": 0.8,
        "dd_ratio_danger": 0.5,
        "dd_ratio_lock": 0.3,
    },
}


def build_time_ok(stock_code: str) -> pd.DataFrame:
    return build_index_time_ok(
        stock_code,
        index_code="399006.SZ",
        ret10_min=-0.08,
        ret20_min=-0.12,
    )


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    df = prepare_df(df)

    df["ma20"] = df["close"].rolling(20, min_periods=20).mean()
    df["ma60"] = df["close"].rolling(60, min_periods=60).mean()
    df["ma120"] = df["close"].rolling(120, min_periods=120).mean()
    df["ret_1"] = df["close"].pct_change(1)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_60"] = df["close"].pct_change(60)
    df["vol_ma30"] = df["volume"].rolling(30, min_periods=30).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma30"]).replace([np.inf, -np.inf], np.nan)
    df["range_pct"] = (df["high"] - df["low"]) / df["close"]

    candle_range = (df["high"] - df["low"]).replace(0, np.nan)
    body = (df["close"] - df["open"]).abs()
    upper_shadow = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0)
    lower_shadow = (df[["open", "close"]].min(axis=1) - df["low"]).clip(lower=0)
    df["body_pct"] = body / candle_range
    df["upper_shadow_pct"] = upper_shadow / candle_range
    df["lower_shadow_pct"] = lower_shadow / candle_range
    df["close_pos"] = (df["close"] - df["low"]) / candle_range

    drop_score = (-df["ret_1"]).clip(lower=0.0, upper=0.08)
    trend_score = (
        0.9 * df["ret_60"].clip(lower=-0.15, upper=1.0)
        + 0.6 * (df["ma20"] / df["ma60"] - 1.0).clip(lower=-0.05, upper=0.25)
    )
    bar_score = (
        0.8 * df["close_pos"].clip(lower=0.0, upper=1.0)
        + 0.7 * df["body_pct"].clip(lower=0.0, upper=1.0)
        + 0.4 * (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=3.0)
    )
    penalty = (
        0.8 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
        + 0.3 * df["lower_shadow_pct"].clip(lower=0.0, upper=1.0)
    )
    df["score"] = (
        0.8 * drop_score + trend_score + bar_score - penalty
    ).replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)

    timing_ok = apply_timing_filter(
        df,
        build_time_ok=build_time_ok,
        use_index_timing=bool(STRATEGY_META.get("use_index_timing", False)),
        apply_filter=_should_apply_timing_in_trade_func(),
    )

    trend_ok = (
        (df["ma20"] > df["ma60"])
        & (df["ma60"] > df["ma120"])
        & (df["ret_60"] > 0.06)
    )
    drop_ok = (
        (df["ret_1"] <= -0.022)
        & (df["ret_1"] >= -0.045)
        & (df["ret_3"] >= -0.10)
    )
    range_ok = (df["range_pct"] >= 0.055) & (df["range_pct"] <= 0.11)
    shape_ok = (
        (df["body_pct"] >= 0.32)
        & (df["close_pos"] >= 0.58)
        & (df["upper_shadow_pct"] <= 0.18)
        & (df["lower_shadow_pct"] <= 0.28)
    )
    volume_ok = (df["vol_ratio"] >= 1.4) & (df["vol_ratio"] <= 3.2)
    buy_cond = trend_ok & drop_ok & range_ok & shape_ok & volume_ok

    time_exit = buy_cond.shift(4)
    take_profit = (df["ret_1"] >= 0.010) | (df["ret_3"] >= 0.022)
    stop_loss = (df["ret_1"] <= -0.038) | (df["ret_3"] <= -0.048) | (df["close"] < df["ma20"])
    sell_cond = time_exit | take_profit | stop_loss

    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)

    _ = timing_ok
    df = apply_guardrails(df, buy_cond, sell_cond, STRATEGY_META["sort_spec"])
    return df


