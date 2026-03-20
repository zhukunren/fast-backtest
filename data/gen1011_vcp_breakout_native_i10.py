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
        "dd_ratio_warning": 0.6,
        "dd_ratio_danger": 0.4,
        "dd_ratio_lock": 0.2,
    },
)

build_time_ok = build_time_ok_factory(
    index_code="000001.SH",
    style="dual_momentum",
)


def _indicators(df: pd.DataFrame) -> None:
    df["ret_1"] = df["close"].pct_change(1)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(8)
    df["vol_ma"] = df["volume"].rolling(30, min_periods=30).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma"]).replace([np.inf, -np.inf], np.nan)
    df["ma_fast"] = df["close"].rolling(20, min_periods=20).mean()
    df["ma_fast_slope"] = df["ma_fast"] - df["ma_fast"].shift(3)
    df["range_pct"] = (df["high"] - df["low"]) / df["close"]

    delta = df["close"].diff()
    gain = delta.clip(lower=0).rolling(6, min_periods=6).mean()
    loss = (-delta.clip(upper=0)).rolling(6, min_periods=6).mean()
    rs = gain / loss
    df["rsi_6"] = 100 - (100 / (1 + rs))

    lower_body = np.minimum(df["open"], df["close"])
    df["lower_shadow"] = (lower_body - df["low"]) / df["close"]
    df["upper_shadow"] = (df["high"] - np.maximum(df["open"], df["close"])) / df["close"]


def _score(df: pd.DataFrame) -> None:
    rsi_score = ((60 - df["rsi_6"]) / 60.0).clip(lower=0.0, upper=1.0)
    shadow_boost = df["lower_shadow"].clip(lower=0.0, upper=0.08)
    vol_boost = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=2.0)
    raw_score = (
        (-df["ret_1"])
        + 0.6 * vol_boost
        - 1.2 * df["range_pct"]
        + 0.2 * rsi_score
        + 0.4 * shadow_boost
        - 0.05 * df["upper_shadow"].clip(lower=0.0, upper=0.08)
    )
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    shadow_ok = df["lower_shadow"] > 0.01
    rsi_ok = df["rsi_6"] < 55
    upper_ok = df["upper_shadow"] < 0.12
    buy_cond = (
        (df["ret_1"] < -0.03)
        & (df["vol_ratio"] > 1.3)
        & (df["close"] > df["ma_fast"])
        & (df["ma_fast_slope"] > 0)
        & (df["range_pct"] > 0.01)
        & (shadow_ok | rsi_ok)
        & upper_ok
    )

    sell_cond = (
        (df["ret_1"] > 0)
        | (df["ret_5"] > 0.04)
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
