from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.generated._manual_support import (
    build_time_ok_factory,
    finalize_score,
    make_strategy_meta,
    run_template_strategy,
)


STRATEGY_META = make_strategy_meta(
    use_index_timing=True,
    use_board_timing=False,
    portfolio_num_j=5,
    portfolio_num_i=2,
)

build_time_ok = build_time_ok_factory(
    index_code="399006.SZ",
    style="band_persistence",
    band_window=20,
)


def _indicators(df: pd.DataFrame) -> None:
    price_range = (df["high"] - df["low"]).replace(0, np.nan)
    df["ma10"] = df["close"].rolling(10, min_periods=10).mean()
    df["ma20"] = df["close"].rolling(20, min_periods=20).mean()
    df["ma60"] = df["close"].rolling(60, min_periods=60).mean()
    df["ma120"] = df["close"].rolling(120, min_periods=120).mean()
    df["ret_1"] = df["close"].pct_change(1)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_20"] = df["close"].pct_change(20)
    df["ret_60"] = df["close"].pct_change(60)
    df["high10_prev"] = df["high"].shift(1).rolling(10, min_periods=10).max()
    df["high20_prev"] = df["high"].shift(1).rolling(20, min_periods=20).max()
    df["low10_prev"] = df["low"].shift(1).rolling(10, min_periods=10).min()
    df["base_width10"] = df["high10_prev"] / df["low10_prev"] - 1.0
    df["range_pct"] = (df["high"] - df["low"]) / df["close"]
    df["range_ma5_prev"] = df["range_pct"].rolling(5, min_periods=5).mean().shift(1)
    df["vol_ma20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma20"]).replace([np.inf, -np.inf], np.nan)
    df["body_pct"] = ((df["close"] - df["open"]).abs() / price_range).clip(lower=0.0, upper=1.0)
    df["close_pos"] = ((df["close"] - df["low"]) / price_range).clip(lower=0.0, upper=1.0)
    df["upper_shadow_pct"] = (
        (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0.0) / price_range
    )
    df["break_dist"] = df["close"] / df["high10_prev"] - 1.0


def _score(df: pd.DataFrame) -> None:
    breakout_score = 1.00 * df["break_dist"].clip(lower=-0.03, upper=0.10)
    compression_score = ((0.12 - df["base_width10"]).clip(lower=0.0, upper=0.12) / 0.12)
    trend_score = (
        0.80 * df["ret_60"].clip(lower=-0.10, upper=1.00)
        + 0.50 * (df["ma20"] / df["ma60"] - 1.0).clip(lower=-0.03, upper=0.20)
    )
    quality_score = (
        0.40 * df["close_pos"].clip(lower=0.0, upper=1.0)
        + 0.30 * df["body_pct"].clip(lower=0.0, upper=1.0)
        + 0.20 * (df["vol_ratio"] - 0.8).clip(lower=-0.5, upper=2.0)
    )
    penalty = 0.60 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
    raw_score = breakout_score + compression_score + trend_score + quality_score - penalty
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    trend_ok = (
        (df["ma20"] > df["ma60"])
        & (df["ma60"] > df["ma120"])
        & (df["ret_60"] > 0.15)
    )
    base_ok = (
        (df["close"].shift(1) <= df["high20_prev"].shift(1) * 1.02)
        & (df["base_width10"] >= 0.025)
        & (df["base_width10"] <= 0.110)
        & (df["range_ma5_prev"] <= 0.055)
    )
    breakout_ok = (
        (df["close"] > df["high10_prev"] * 1.003)
        & (df["ret_1"] >= 0.012)
        & (df["ret_1"] <= 0.055)
        & (df["close_pos"] >= 0.72)
        & (df["body_pct"] >= 0.32)
        & (df["upper_shadow_pct"] <= 0.12)
    )
    volume_ok = (df["vol_ratio"] >= 1.00) & (df["vol_ratio"] <= 2.40)
    buy_cond = trend_ok & base_ok.fillna(False) & breakout_ok & volume_ok

    time_exit = buy_cond.shift(5)
    take_profit = (df["ret_5"] >= 0.070) | (df["close"] >= df["high20_prev"] * 1.07)
    stop_loss = (df["close"] < df["ma10"]) | (df["ret_1"] <= -0.045) | (df["ret_3"] <= -0.050)
    sell_cond = time_exit | take_profit | stop_loss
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
