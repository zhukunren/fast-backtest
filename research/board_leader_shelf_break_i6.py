from __future__ import annotations

import numpy as np
import pandas as pd

from research.common.board_leader_common import (
    build_index_time_ok,
    build_top_board_time_ok_factory,
    run_board_leader_strategy,
)
from strategies.generated._manual_support import finalize_score, make_strategy_meta


STRATEGY_META = make_strategy_meta(
    use_index_timing=True,
    use_board_timing=True,
    require_board_member=True,
    portfolio_num_j=3,
    portfolio_num_i=2,
)


def build_time_ok(stock_code: str) -> pd.DataFrame:
    return build_index_time_ok(
        stock_code,
        index_code="399006.SZ",
        ret10_min=-0.02,
        ret20_min=-0.04,
    )


build_board_time_ok = build_top_board_time_ok_factory(
    top_n=3,
    score_mode="steady",
    ret_3_min=0.010,
    ret_5_min=0.020,
    intraday_min=-0.010,
)


def _indicators(df: pd.DataFrame) -> None:
    price_range = (df["high"] - df["low"]).replace(0, np.nan)
    df["ma10"] = df["close"].rolling(10, min_periods=10).mean()
    df["ma20"] = df["close"].rolling(20, min_periods=20).mean()
    df["ma60"] = df["close"].rolling(60, min_periods=60).mean()
    df["ret_1"] = df["close"].pct_change(1)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_20"] = df["close"].pct_change(20)
    df["ret_60"] = df["close"].pct_change(60)
    df["high_10_prev"] = df["high"].shift(1).rolling(10, min_periods=10).max()
    df["high_20_prev"] = df["high"].shift(1).rolling(20, min_periods=20).max()
    df["low_10_prev"] = df["low"].shift(1).rolling(10, min_periods=10).min()
    df["base_width_10"] = df["high_10_prev"] / df["low_10_prev"] - 1.0
    df["vol_ma20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma20"]).replace([np.inf, -np.inf], np.nan)
    df["range_pct"] = (df["high"] - df["low"]) / df["close"]
    df["close_pos"] = ((df["close"] - df["low"]) / price_range).clip(lower=0.0, upper=1.0)
    df["body_pct"] = ((df["close"] - df["open"]).abs() / price_range).clip(lower=0.0, upper=1.0)
    df["upper_shadow_pct"] = (
        (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0.0) / price_range
    )
    df["dist_high_20"] = df["close"] / df["high_20_prev"] - 1.0


def _score(df: pd.DataFrame) -> None:
    breakout_score = (df["close"] / df["high_10_prev"] - 1.0).clip(lower=-0.04, upper=0.12)
    compression_score = (0.12 - df["base_width_10"]).clip(lower=0.0, upper=0.12) / 0.12
    trend_score = df["ret_60"].clip(lower=-0.10, upper=1.00)
    volume_score = (df["vol_ratio"] - 0.9).clip(lower=-0.5, upper=3.5)
    close_score = df["close_pos"].clip(lower=0.0, upper=1.0)
    raw_score = (
        1.00 * breakout_score
        + 0.80 * compression_score
        + 0.80 * trend_score
        + 0.60 * volume_score
        + 0.40 * close_score
    )
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    trend_ok = (
        (df["ma20"] > df["ma60"])
        & (df["ret_20"] >= 0.10)
        & (df["ret_60"] >= 0.20)
    )
    base_ok = (
        (df["dist_high_20"] >= -0.06)
        & (df["base_width_10"] >= 0.02)
        & (df["base_width_10"] <= 0.11)
        & (df["vol_ratio"] >= 0.70)
        & (df["vol_ratio"] <= 2.20)
    )
    breakout_ok = (
        (df["close"] > df["high_10_prev"] * 1.002)
        & (df["ret_1"] >= 0.010)
        & (df["ret_1"] <= 0.070)
        & (df["close_pos"] >= 0.70)
        & (df["body_pct"] >= 0.18)
        & (df["upper_shadow_pct"] <= 0.18)
        & (df["vol_ratio"] >= 1.10)
    )
    buy_cond = trend_ok & base_ok & breakout_ok

    time_exit = buy_cond.shift(6)
    take_profit = (df["ret_5"] >= 0.080) | (df["close"] >= df["ma10"] * 1.10)
    stop_loss = (df["close"] < df["ma10"]) | (df["ret_1"] <= -0.050)
    sell_cond = time_exit | take_profit | stop_loss
    return buy_cond, sell_cond


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    return run_board_leader_strategy(
        df,
        strategy_meta=STRATEGY_META,
        build_time_ok=build_time_ok,
        build_board_time_ok=build_board_time_ok,
        indicators_block=_indicators,
        score_block=_score,
        conditions_block=_conditions,
    )


