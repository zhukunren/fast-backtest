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
    "use_index_timing": bool_env("VSD_USE_INDEX_TIMING", True),
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "portfolio_num_j": int_env("VSD_PORTFOLIO_J", 5),
    "portfolio_num_i": int_env("VSD_PORTFOLIO_I", 2),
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
    index_code = str(os.environ.get("VSD_INDEX_CODE", "399006.SZ")).strip() or "399006.SZ"
    return build_index_time_ok(
        stock_code,
        index_code=index_code,
        ret10_min=float_env("VSD_RET10_MIN", -0.05),
        ret20_min=float_env("VSD_RET20_MIN", -0.08),
    )


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    df = prepare_df(df)

    df["ret_1"] = df["close"].pct_change(1)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_8"] = df["close"].pct_change(8)
    df["ret_20"] = df["close"].pct_change(20)
    df["ma20"] = df["close"].rolling(20, min_periods=20).mean()
    df["ma60"] = df["close"].rolling(60, min_periods=60).mean()
    df["dev_ma20"] = df["close"] / df["ma20"] - 1.0

    df["vol_ma30"] = df["volume"].rolling(30, min_periods=30).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma30"]).replace([np.inf, -np.inf], np.nan)
    df["vol_20"] = df["ret_1"].rolling(20, min_periods=20).std()

    price_range = (df["high"] - df["low"]).replace(0, np.nan)
    df["range_pct"] = (df["high"] - df["low"]) / df["close"]
    df["close_pos"] = (df["close"] - df["low"]) / price_range
    df["body_pct"] = (df["close"] - df["open"]).abs() / price_range

    drop_score = (-df["ret_1"]).clip(lower=0.0, upper=0.12)
    vol_boost = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=3.0)
    reclaim_score = df["close_pos"].clip(lower=0.0, upper=1.0)
    trend_score = (df["close"] / df["ma20"] - 1.0).clip(lower=-0.15, upper=0.15)
    raw_score = (
        1.10 * drop_score
        + 0.70 * vol_boost
        + 0.45 * reclaim_score
        + 0.20 * trend_score
        - 0.90 * df["range_pct"].clip(lower=0.0, upper=0.20)
        - 0.80 * df["vol_20"].clip(lower=0.0, upper=0.12)
    )
    df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)

    _ = apply_timing_filter(
        df,
        build_time_ok=build_time_ok,
        use_index_timing=bool(STRATEGY_META.get("use_index_timing", False)),
        apply_filter=_should_apply_timing_in_trade_func(),
    )

    dip_ok = (
        (df["ret_1"] < float_env("VSD_RET1_MAX", -0.03))
        & (df["ret_1"] > float_env("VSD_RET1_MIN", -0.09))
    )
    vol_ok = df["vol_ratio"] > float_env("VSD_VOL_MIN", 1.25)
    reclaim_ok = df["close_pos"] > float_env("VSD_CLOSE_POS_MIN", 0.62)
    range_ok = df["range_pct"] < float_env("VSD_RANGE_MAX", 0.14)
    volatility_ok = df["vol_20"] < float_env("VSD_VOL20_MAX", 0.10)
    trend_ok = (
        (df["close"] > df["ma20"] * float_env("VSD_MA20_FLOOR", 0.97))
        & (df["ret_20"] > float_env("VSD_RET20_MIN", -0.03))
    )
    buy_cond = dip_ok & vol_ok & reclaim_ok & range_ok & volatility_ok & trend_ok

    time_exit = buy_cond.shift(int_env("VSD_HOLD_DAYS", 6))
    take_profit = (
        (df["ret_1"] > float_env("VSD_TP_RET1", 0.012))
        | (df["ret_8"] > float_env("VSD_TP_RET8", 0.08))
        | (df["dev_ma20"] > float_env("VSD_TP_DEV20", 0.06))
    )
    stop_loss = (
        (df["ret_1"] < float_env("VSD_SL_RET1", -0.06))
        | (df["close"] < df["ma20"] * float_env("VSD_SL_MA20_MULT", 0.95))
    )
    sell_cond = time_exit | take_profit | stop_loss

    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)
    df = apply_guardrails(df, buy_cond, sell_cond, STRATEGY_META["sort_spec"])
    return df


