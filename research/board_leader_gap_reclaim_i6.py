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
        ret10_min=-0.03,
        ret20_min=-0.06,
    )


build_board_time_ok = build_top_board_time_ok_factory(
    top_n=4,
    score_mode="thrust",
    ret_3_min=0.012,
    ret_5_min=0.015,
    intraday_min=0.0,
)


def _indicators(df: pd.DataFrame) -> None:
    price_range = (df["high"] - df["low"]).replace(0, np.nan)
    df["ma20"] = df["close"].rolling(20, min_periods=20).mean()
    df["ma60"] = df["close"].rolling(60, min_periods=60).mean()
    df["ma120"] = df["close"].rolling(120, min_periods=120).mean()
    df["ret_1"] = df["close"].pct_change(1)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_20"] = df["close"].pct_change(20)
    df["ret_60"] = df["close"].pct_change(60)
    df["prev_close"] = df["close"].shift(1)
    df["gap_open"] = df["open"] / df["prev_close"] - 1.0
    df["close_vs_prev"] = df["close"] / df["prev_close"] - 1.0
    df["intraday_recovery"] = df["close"] / df["open"] - 1.0
    df["vol_ma20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma20"]).replace([np.inf, -np.inf], np.nan)
    df["range_pct"] = (df["high"] - df["low"]) / df["close"]
    df["body_pct"] = ((df["close"] - df["open"]).abs() / price_range).clip(lower=0.0, upper=1.0)
    df["close_pos"] = ((df["close"] - df["low"]) / price_range).clip(lower=0.0, upper=1.0)
    df["upper_shadow_pct"] = (
        (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0.0) / price_range
    )


def _score(df: pd.DataFrame) -> None:
    reclaim_score = (
        1.10 * df["close_vs_prev"].clip(lower=-0.04, upper=0.10)
        + 0.90 * df["intraday_recovery"].clip(lower=-0.03, upper=0.10)
        + 0.40 * df["close_pos"].clip(lower=0.0, upper=1.0)
    )
    trend_score = (
        0.80 * df["ret_60"].clip(lower=-0.10, upper=1.10)
        + 0.40 * (df["ma20"] / df["ma60"] - 1.0).clip(lower=-0.05, upper=0.25)
    )
    volume_score = (df["vol_ratio"] - 0.9).clip(lower=-0.5, upper=3.5)
    penalty = 0.60 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
    raw_score = reclaim_score + trend_score + 0.40 * volume_score - penalty
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    trend_ok = (
        (df["ma20"] > df["ma60"])
        & (df["ma60"] > df["ma120"])
        & (df["ret_60"] > 0.08)
    )
    gap_ok = (df["gap_open"] <= -0.012) & (df["gap_open"] >= -0.060)
    reclaim_ok = (
        (df["close_vs_prev"] >= 0.003)
        & (df["intraday_recovery"] >= 0.020)
        & (df["close_pos"] >= 0.70)
        & (df["body_pct"] >= 0.28)
        & (df["upper_shadow_pct"] <= 0.22)
    )
    structure_ok = (
        (df["range_pct"] >= 0.035)
        & (df["range_pct"] <= 0.120)
        & (df["ret_3"] >= -0.08)
    )
    volume_ok = (df["vol_ratio"] >= 1.00) & (df["vol_ratio"] <= 3.50)
    buy_cond = trend_ok & gap_ok & reclaim_ok & structure_ok & volume_ok

    time_exit = buy_cond.shift(4)
    take_profit = (df["ret_3"] >= 0.050) | (df["close"] >= df["ma20"] * 1.06)
    stop_loss = (df["close"] < df["ma20"] * 0.995) | (df["ret_1"] <= -0.050)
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


