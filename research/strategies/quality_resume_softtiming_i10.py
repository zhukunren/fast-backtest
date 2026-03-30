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
    index_code="000001.SH",
    style="low_vol_uptrend",
    slow=60,
    volatility_window=20,
    volatility_cap=0.028,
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
    df["vol20"] = df["ret_1"].rolling(20, min_periods=20).std()
    df["vol_ma20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma20"]).replace([np.inf, -np.inf], np.nan)
    df["dev10"] = df["close"] / df["ma10"] - 1.0
    df["dev20"] = df["close"] / df["ma20"] - 1.0
    df["stack_gap"] = df["ma10"] / df["ma60"] - 1.0
    df["range_pct"] = (df["high"] - df["low"]) / df["close"]
    df["body_pct"] = ((df["close"] - df["open"]).abs() / price_range).clip(lower=0.0, upper=1.0)
    df["close_pos"] = ((df["close"] - df["low"]) / price_range).clip(lower=0.0, upper=1.0)
    df["upper_shadow_pct"] = (
        (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0.0) / price_range
    )


def _score(df: pd.DataFrame) -> None:
    trend_score = (
        0.90 * df["ret_60"].clip(lower=-0.10, upper=0.90)
        + 0.80 * df["stack_gap"].clip(lower=-0.03, upper=0.18)
    )
    reset_score = (
        0.90 * (-df["dev10"]).clip(lower=0.0, upper=0.05)
        + 0.60 * (-df["dev20"]).clip(lower=0.0, upper=0.07)
    )
    quality_score = (
        0.50 * df["close_pos"].clip(lower=0.0, upper=1.0)
        + 0.40 * df["body_pct"].clip(lower=0.0, upper=1.0)
        + 0.30 * (1.8 - df["vol_ratio"]).clip(lower=-0.5, upper=1.0)
    )
    penalty = (
        0.50 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
        + 0.40 * df["vol20"].clip(lower=0.0, upper=0.08)
    )
    raw_score = trend_score + reset_score + quality_score - penalty
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    trend_ok = (
        (df["ma10"] > df["ma20"])
        & (df["ma20"] > df["ma60"])
        & (df["ma60"] > df["ma120"])
        & (df["ret_60"] > 0.12)
        & (df["stack_gap"] > 0.025)
    )
    setup_ok = (
        (df["dev10"] >= -0.028)
        & (df["dev10"] <= 0.010)
        & (df["dev20"] >= -0.045)
        & (df["dev20"] <= 0.010)
        & (df["ret_3"] >= -0.045)
        & (df["ret_3"] <= 0.035)
        & (df["vol20"] <= 0.045)
    )
    confirm_ok = (
        (df["ret_1"] >= 0.004)
        & (df["close"] > df["ma10"])
        & (df["close_pos"] >= 0.58)
        & (df["body_pct"] >= 0.20)
        & (df["upper_shadow_pct"] <= 0.18)
        & (df["vol_ratio"] >= 0.85)
        & (df["vol_ratio"] <= 1.90)
        & (df["range_pct"] <= 0.075)
    )
    buy_cond = trend_ok & setup_ok & confirm_ok

    time_exit = buy_cond.shift(6)
    take_profit = (df["ret_5"] >= 0.060) | (df["close"] >= df["ma10"] * 1.06)
    stop_loss = (df["close"] < df["ma20"]) | (df["ret_3"] <= -0.040)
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
