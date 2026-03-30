from __future__ import annotations

import os

import numpy as np
import pandas as pd

from research.common.style_common import bool_env, build_index_time_ok, float_env, int_env, prepare_df
from core.market_timing import (
    _should_apply_timing_in_trade_func,
    apply_timing_filter,
)
from strategies.templates.guardrails import apply_guardrails


STRATEGY_META = {
    "sort_spec": ["-score"],
    "use_index_timing": bool_env("HAM_USE_INDEX_TIMING", True),
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "portfolio_num_j": int_env("HAM_PORTFOLIO_J", 5),
    "portfolio_num_i": int_env("HAM_PORTFOLIO_I", 2),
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
    index_code = str(os.environ.get("HAM_INDEX_CODE", "399006.SZ")).strip() or "399006.SZ"
    return build_index_time_ok(
        stock_code,
        index_code=index_code,
        ret10_min=float_env("HAM_RET10_MIN", -0.03),
        ret20_min=float_env("HAM_RET20_MIN", -0.06),
    )


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    df = prepare_df(df)

    df["ret_1"] = df["close"].pct_change(1)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_20"] = df["close"].pct_change(20)
    df["ret_60"] = df["close"].pct_change(60)
    df["ma20"] = df["close"].rolling(20, min_periods=20).mean()
    df["ma60"] = df["close"].rolling(60, min_periods=60).mean()
    df["ma20_slope"] = df["ma20"] - df["ma20"].shift(3)

    df["vol_ma30"] = df["volume"].rolling(30, min_periods=30).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma30"]).replace([np.inf, -np.inf], np.nan)

    candle_range = (df["high"] - df["low"]).replace(0, np.nan)
    lower_shadow = (df[["open", "close"]].min(axis=1) - df["low"]).clip(lower=0)
    upper_shadow = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0)
    body = (df["close"] - df["open"]).abs()
    df["range_pct"] = (df["high"] - df["low"]) / df["close"]
    df["lower_shadow_pct"] = lower_shadow / candle_range
    df["upper_shadow_pct"] = upper_shadow / candle_range
    df["body_pct"] = body / candle_range
    df["close_pos"] = (df["close"] - df["low"]) / candle_range

    delta = df["close"].diff()
    gain = delta.clip(lower=0).rolling(6, min_periods=6).mean()
    loss = (-delta.clip(upper=0)).rolling(6, min_periods=6).mean()
    rs = gain / loss
    df["rsi_6"] = 100 - (100 / (1 + rs))

    shadow_score = df["lower_shadow_pct"].clip(lower=0.0, upper=1.5)
    rsi_score = ((50.0 - df["rsi_6"]) / 50.0).clip(lower=0.0, upper=1.2)
    vol_boost = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=3.0)
    close_score = df["close_pos"].clip(lower=0.0, upper=1.0)
    raw_score = (
        (-df["ret_1"]).clip(lower=0.0, upper=0.10)
        + 0.80 * shadow_score
        + 0.50 * rsi_score
        + 0.60 * vol_boost
        + 0.35 * close_score
        - 0.80 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
        - 0.70 * df["range_pct"].clip(lower=0.0, upper=0.18)
    )
    df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)

    _ = apply_timing_filter(
        df,
        build_time_ok=build_time_ok,
        use_index_timing=bool(STRATEGY_META.get("use_index_timing", False)),
        apply_filter=_should_apply_timing_in_trade_func(),
    )

    hammer_ok = (
        (df["lower_shadow_pct"] > float_env("HAM_LOWER_SHADOW_MIN", 0.22))
        & (df["body_pct"] < float_env("HAM_BODY_MAX", 0.60))
        & (df["upper_shadow_pct"] < float_env("HAM_UPPER_SHADOW_MAX", 0.22))
        & (df["close_pos"] > float_env("HAM_CLOSE_POS_MIN", 0.68))
    )
    dip_ok = (
        (df["ret_1"] < float_env("HAM_RET1_MAX", -0.025))
        & (df["ret_1"] > float_env("HAM_RET1_MIN", -0.085))
    )
    trend_ok = (
        (df["close"] > df["ma20"] * float_env("HAM_MA20_FLOOR", 0.98))
        & (df["ret_60"] > float_env("HAM_RET60_MIN", -0.05))
        & (df["ma20_slope"] > float_env("HAM_MA20_SLOPE_MIN", -0.01))
    )
    vol_ok = df["vol_ratio"] > float_env("HAM_VOL_MIN", 1.2)
    rsi_ok = df["rsi_6"] < float_env("HAM_RSI_MAX", 48.0)
    range_ok = df["range_pct"] < float_env("HAM_RANGE_MAX", 0.12)
    buy_cond = hammer_ok & dip_ok & trend_ok & vol_ok & rsi_ok & range_ok

    time_exit = buy_cond.shift(int_env("HAM_HOLD_DAYS", 6))
    take_profit = (
        (df["ret_1"] > float_env("HAM_TP_RET1", 0.018))
        | (df["ret_5"] > float_env("HAM_TP_RET5", 0.08))
        | (df["rsi_6"] > float_env("HAM_TP_RSI", 68.0))
    )
    stop_loss = (
        (df["ret_1"] < float_env("HAM_SL_RET1", -0.055))
        | (df["close"] < df["ma20"] * float_env("HAM_SL_MA20_MULT", 0.97))
    )
    sell_cond = time_exit | take_profit | stop_loss

    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)
    df = apply_guardrails(df, buy_cond, sell_cond, STRATEGY_META["sort_spec"])
    return df


