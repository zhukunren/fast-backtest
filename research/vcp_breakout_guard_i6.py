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
    "use_index_timing": bool_env("VBG_USE_INDEX_TIMING", True),
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "portfolio_num_j": 1,
    "portfolio_num_i": 6,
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
    df["ret_20"] = df["close"].pct_change(20)
    df["ret_60"] = df["close"].pct_change(60)
    df["range_pct"] = (df["high"] - df["low"]) / df["close"]
    df["range_ma10"] = df["range_pct"].rolling(10, min_periods=10).mean()
    df["range_ma30"] = df["range_pct"].rolling(30, min_periods=30).mean()
    df["vol_ma10"] = df["volume"].rolling(10, min_periods=10).mean()
    df["vol_ma30"] = df["volume"].rolling(30, min_periods=30).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma30"]).replace([np.inf, -np.inf], np.nan)
    df["high_20_prev"] = df["high"].shift(1).rolling(20, min_periods=20).max()
    df["high_60_prev"] = df["high"].shift(1).rolling(60, min_periods=60).max()
    df["breakout_margin"] = df["close"] / df["high_20_prev"] - 1.0

    candle_range = (df["high"] - df["low"]).replace(0, np.nan)
    body = (df["close"] - df["open"]).abs()
    upper_shadow = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0)
    df["body_pct"] = body / candle_range
    df["upper_shadow_pct"] = upper_shadow / candle_range
    df["close_pos"] = (df["close"] - df["low"]) / candle_range

    tightness_score = (
        (1.0 - (df["range_ma10"] / df["range_ma30"]).clip(lower=0.0, upper=1.5)).clip(lower=-0.2, upper=1.0)
        + (1.0 - (df["vol_ma10"] / df["vol_ma30"]).clip(lower=0.0, upper=1.5)).clip(lower=-0.2, upper=1.0)
    )
    breakout_score = (
        1.2 * df["breakout_margin"].clip(lower=-0.05, upper=0.12)
        + 0.6 * df["close_pos"].clip(lower=0.0, upper=1.0)
        + 0.4 * df["body_pct"].clip(lower=0.0, upper=1.0)
    )
    trend_score = (
        0.8 * df["ret_60"].clip(lower=-0.15, upper=1.0)
        + 0.6 * (df["ma20"] / df["ma60"] - 1.0).clip(lower=-0.05, upper=0.25)
    )
    volume_score = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=3.0)
    penalty = 0.8 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
    df["score"] = (
        0.9 * tightness_score
        + breakout_score
        + trend_score
        + 0.4 * volume_score
        - penalty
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
        & (df["ret_60"] > 0.10)
    )
    compression_ok = (
        (df["range_ma10"] <= df["range_ma30"] * 0.80)
        & (df["vol_ma10"] <= df["vol_ma30"] * 0.92)
        & (df["close"] >= df["ma20"])
    )
    breakout_ok = (
        (df["close"] >= df["high_20_prev"] * 1.003)
        & (df["close"] >= df["high_60_prev"] * 0.96)
        & (df["close_pos"] >= 0.75)
        & (df["body_pct"] >= 0.35)
        & (df["upper_shadow_pct"] <= 0.20)
    )
    liquidity_ok = (df["vol_ratio"] >= 1.1) & (df["vol_ratio"] <= 4.0)
    buy_cond = trend_ok & compression_ok & breakout_ok & liquidity_ok

    time_exit = buy_cond.shift(7)
    take_profit = (df["ret_5"] >= 0.08) | (df["ret_3"] >= 0.05)
    stop_loss = (df["close"] < df["ma20"]) | (df["close"] < df["high_20_prev"]) | (df["ret_3"] <= -0.05)
    sell_cond = time_exit | take_profit | stop_loss

    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)

    _ = timing_ok
    df = apply_guardrails(df, buy_cond, sell_cond, STRATEGY_META["sort_spec"])
    return df


