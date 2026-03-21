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
)

build_time_ok = build_time_ok_factory(
    index_code="000300.SH",
    style="dual_momentum",
)


def _indicators(df: pd.DataFrame) -> None:
    df["ret_1"] = df["close"].pct_change(1)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(5)
    df["ma_fast"] = df["close"].rolling(20, min_periods=20).mean()
    df["vol_ma"] = df["volume"].rolling(30, min_periods=30).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma"]).replace([np.inf, -np.inf], np.nan)
    df["range_pct"] = (df["high"] - df["low"]) / df["close"]

    price_range = (df["high"] - df["low"]).replace(0, np.nan)
    df["close_pos"] = (df["close"] - df["low"]) / price_range

    delta = df["close"].diff()
    gain = delta.clip(lower=0).rolling(6, min_periods=6).mean()
    loss = (-delta.clip(upper=0)).rolling(6, min_periods=6).mean()
    rs = gain / loss
    df["rsi_6"] = 100 - (100 / (1 + rs))


def _score(df: pd.DataFrame) -> None:
    dip_strength = (-df["ret_1"]).clip(lower=0.0, upper=0.2)
    vol_boost = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=2.5)
    rebound_score = df["close_pos"].clip(lower=0.0, upper=1.0)
    rsi_score = ((65 - df["rsi_6"]) / 65.0).clip(lower=0.0, upper=1.0)
    range_penalty = df["range_pct"].clip(lower=0.0, upper=0.15)
    raw_score = (
        1.0 * dip_strength
        + 0.9 * vol_boost
        + 0.2 * rebound_score
        + 0.1 * rsi_score
        - 0.6 * range_penalty
    )
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    buy_cond = (
        (df["ret_1"] < -0.03)
        & (df["vol_ratio"] > 1.33)
        & (df["close"] > df["ma_fast"])
        & (df["close_pos"] > 0.1)
    )

    take_profit = (
        (df["ret_1"] > 0)
        | (df["ret_5"] > 0.04)
        | (df["ret_3"] > 0.05)
    )
    trend_break = df["close"] < df["ma_fast"]
    hard_stop = df["ret_1"] < -0.08
    sell_cond = take_profit | trend_break | hard_stop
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
