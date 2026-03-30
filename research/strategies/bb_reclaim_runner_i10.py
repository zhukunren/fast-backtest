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
    "use_index_timing": bool_env("BBR_USE_INDEX_TIMING", True),
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "portfolio_num_j": int_env("BBR_PORTFOLIO_J", 5),
    "portfolio_num_i": int_env("BBR_PORTFOLIO_I", 2),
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
    index_code = str(os.environ.get("BBR_INDEX_CODE", "399006.SZ")).strip() or "399006.SZ"
    return build_index_time_ok(
        stock_code,
        index_code=index_code,
        ret10_min=float_env("BBR_RET10_MIN", -0.06),
        ret20_min=float_env("BBR_RET20_MIN", -0.10),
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
    df["ma20_slope"] = df["ma20"] - df["ma20"].shift(5)
    df["std_20"] = df["close"].rolling(20, min_periods=20).std()
    df["upper"] = df["ma20"] + 2.0 * df["std_20"]
    df["lower"] = df["ma20"] - 2.0 * df["std_20"]
    df["zscore"] = (df["close"] - df["ma20"]) / df["std_20"]

    delta = df["close"].diff()
    gain = delta.clip(lower=0).rolling(14, min_periods=14).mean()
    loss = (-delta.clip(upper=0)).rolling(14, min_periods=14).mean()
    rs = gain / loss
    df["rsi_14"] = 100 - (100 / (1 + rs))

    df["vol_ma20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma20"]).replace([np.inf, -np.inf], np.nan)

    price_range = (df["high"] - df["low"]).replace(0, np.nan)
    df["range_pct"] = (df["high"] - df["low"]) / df["close"]
    df["close_pos"] = (df["close"] - df["low"]) / price_range
    df["body_pct"] = (df["close"] - df["open"]).abs() / price_range
    df["dev_ma20"] = df["close"] / df["ma20"] - 1.0
    prev_close = df["close"].shift(1)
    df["gap"] = df["open"] / prev_close - 1.0

    z_score = (-df["zscore"]).clip(lower=0.0, upper=5.0)
    rsi_score = ((45.0 - df["rsi_14"]) / 45.0).clip(lower=0.0, upper=1.2)
    vol_boost = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=3.5)
    close_strength = df["close_pos"].clip(lower=0.0, upper=1.0)
    trend_support = (df["ma20"] / df["ma60"] - 1.0).clip(lower=-0.2, upper=0.2)
    raw_score = (
        1.20 * z_score
        + 0.70 * rsi_score
        + 0.60 * vol_boost
        + 0.50 * close_strength
        + 0.35 * trend_support
        - 0.70 * df["range_pct"].clip(lower=0.0, upper=0.16)
    )
    df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)

    _ = apply_timing_filter(
        df,
        build_time_ok=build_time_ok,
        use_index_timing=bool(STRATEGY_META.get("use_index_timing", False)),
        apply_filter=_should_apply_timing_in_trade_func(),
    )

    oversold = (df["close"] < df["lower"]) | (df["zscore"] < float_env("BBR_Z_MIN", -1.35))
    rsi_ok = df["rsi_14"] < float_env("BBR_RSI_MAX", 33.0)
    volume_ok = df["vol_ratio"] > float_env("BBR_VOL_MIN", 1.05)
    reclaim_ok = (df["close_pos"] > float_env("BBR_CLOSE_POS_MIN", 0.72)) & (
        df["body_pct"] < float_env("BBR_BODY_MAX", 0.72)
    )
    drop_ok = (
        (df["gap"] < float_env("BBR_GAP_MAX", -0.005))
        | (df["ret_1"] < float_env("BBR_RET1_MAX", -0.025))
        | (df["ret_3"] < float_env("BBR_RET3_MAX", -0.05))
    )
    trend_ok = (
        (df["close"] > df["ma60"] * float_env("BBR_MA60_FLOOR", 0.90))
        & (df["ma20_slope"] > float_env("BBR_MA20_SLOPE_MIN", -0.02))
        & (df["ret_60"] > float_env("BBR_RET60_MIN", -0.20))
    )
    risk_ok = df["range_pct"] < float_env("BBR_RANGE_MAX", 0.10)
    buy_cond = oversold & rsi_ok & volume_ok & reclaim_ok & drop_ok & trend_ok & risk_ok

    time_exit = buy_cond.shift(int_env("BBR_HOLD_DAYS", 8))
    take_profit = (
        (df["close"] >= df["ma20"] * float_env("BBR_TP_MA20_MULT", 1.03))
        | (df["rsi_14"] > float_env("BBR_TP_RSI", 64.0))
        | (df["ret_5"] > float_env("BBR_TP_RET5", 0.12))
    )
    stop_loss = (
        (df["close"] < df["lower"] * float_env("BBR_SL_LOWER_MULT", 0.95))
        | (df["ret_1"] < float_env("BBR_SL_RET1", -0.075))
    )
    sell_cond = time_exit | take_profit | stop_loss

    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)
    df = apply_guardrails(df, buy_cond, sell_cond, STRATEGY_META["sort_spec"])
    return df


