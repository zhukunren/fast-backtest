from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.generated._manual_support import (
    build_board_time_ok,
    build_time_ok_factory,
    finalize_score,
    make_strategy_meta,
    run_template_strategy,
)


STRATEGY_META = make_strategy_meta(
    use_index_timing=True,
    use_board_timing=True,
    portfolio_num_j=5,
    portfolio_num_i=2,
    risk_control={
        "enable_nv": False,
        "enable_dd": False,
        "warn_dd": -0.06,
        "danger_dd": -0.10,
        "lock_dd": -0.14,
        "dd_ratio_warning": 0.9,
        "dd_ratio_danger": 0.7,
        "dd_ratio_lock": 0.5,
    },
)

build_time_ok = build_time_ok_factory(
    index_code="000001.SH",
    style="dual_momentum",
)


def _indicators(df: pd.DataFrame) -> None:
    df["ret_1"] = df["close"].pct_change(1)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_4"] = df["close"].pct_change(4)
    df["ma_fast"] = df["close"].rolling(18, min_periods=18).mean()
    df["ma_fast_slope"] = df["ma_fast"] - df["ma_fast"].shift(3)
    df["vol_ma"] = df["volume"].rolling(25, min_periods=25).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma"]).replace([np.inf, -np.inf], np.nan)
    df["range_pct"] = (df["high"] - df["low"]) / df["close"]

    delta = df["close"].diff()
    gain = delta.clip(lower=0).rolling(7, min_periods=7).mean()
    loss = (-delta.clip(upper=0)).rolling(7, min_periods=7).mean()
    rs = gain / loss
    df["rsi_7"] = 100 - (100 / (1 + rs))

    lower_body = np.minimum(df["open"], df["close"])
    df["lower_shadow"] = (lower_body - df["low"]) / df["close"]


def _score(df: pd.DataFrame) -> None:
    dip_strength = (-df["ret_1"]).clip(lower=0.0, upper=0.2)
    vol_boost = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=2.5)
    rsi_score = ((60 - df["rsi_7"]) / 60.0).clip(lower=0.0, upper=1.0)
    shadow_boost = df["lower_shadow"].clip(lower=0.0, upper=0.08)
    range_penalty = df["range_pct"].clip(lower=0.0, upper=0.15)
    raw_score = (
        1.0 * dip_strength
        + 0.8 * vol_boost
        + 0.3 * rsi_score
        + 0.3 * shadow_boost
        - 0.6 * range_penalty
    )
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    dip_ok = df["ret_1"] < -0.03
    volume_ok = df["vol_ratio"] > 1.25
    trend_ok = (df["close"] > df["ma_fast"]) & (df["ma_fast_slope"] > 0)
    rsi_ok = df["rsi_7"] < 55
    shadow_ok = df["lower_shadow"] > 0.01
    range_ok = df["range_pct"] > 0.01
    buy_cond = dip_ok & volume_ok & trend_ok & range_ok & (rsi_ok | shadow_ok)

    sell_cond = (
        (df["ret_1"] > 0)
        | (df["ret_4"] > 0.05)
        | (df["close"] < df["ma_fast"])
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
