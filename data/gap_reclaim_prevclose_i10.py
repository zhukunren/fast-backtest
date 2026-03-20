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
    sort_spec=["-score", "-close_pos"],
    use_index_timing=True,
    portfolio_num_j=5,
    portfolio_num_i=2,
)

build_time_ok = build_time_ok_factory(
    index_code="000001.SH",
    style="dual_momentum",
)


def _indicators(df: pd.DataFrame) -> None:
    price_range = (df["high"] - df["low"]).replace(0, np.nan)
    df["ma20"] = df["close"].rolling(20, min_periods=20).mean()
    df["ma60"] = df["close"].rolling(60, min_periods=60).mean()
    df["ma120"] = df["close"].rolling(120, min_periods=120).mean()
    df["ema10"] = df["close"].ewm(span=10, adjust=False).mean()
    df["ret_1"] = df["close"].pct_change(1)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_20"] = df["close"].pct_change(20)
    df["ret_60"] = df["close"].pct_change(60)
    df["prev_close"] = df["close"].shift(1)
    df["gap_open"] = df["open"] / df["prev_close"] - 1.0
    df["intraday_recovery"] = df["close"] / df["open"] - 1.0
    df["reclaim_prev"] = df["close"] / df["prev_close"] - 1.0
    df["dev20"] = df["close"] / df["ma20"] - 1.0
    df["vol_ma20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma20"]).replace([np.inf, -np.inf], np.nan)
    df["range_pct"] = (df["high"] - df["low"]) / df["close"]
    df["close_pos"] = ((df["close"] - df["low"]) / price_range).clip(lower=0.0, upper=1.0)
    df["body_pct"] = ((df["close"] - df["open"]).abs() / price_range).clip(lower=0.0, upper=1.0)
    df["upper_shadow_pct"] = (
        (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0.0) / price_range
    )


def _score(df: pd.DataFrame) -> None:
    trend_score = (
        0.80 * (df["ma20"] / df["ma60"] - 1.0).clip(lower=-0.05, upper=0.20)
        + 0.50 * df["ret_60"].clip(lower=-0.10, upper=0.80)
    )
    gap_score = (
        0.70 * (-df["gap_open"]).clip(lower=0.0, upper=0.05)
        + 0.90 * df["reclaim_prev"].clip(lower=-0.02, upper=0.08)
        + 0.60 * df["intraday_recovery"].clip(lower=-0.02, upper=0.10)
    )
    finish_score = (
        0.50 * df["close_pos"].clip(lower=0.0, upper=1.0)
        + 0.30 * df["body_pct"].clip(lower=0.0, upper=1.0)
        + 0.20 * (df["vol_ratio"] - 0.9).clip(lower=-0.4, upper=1.6)
    )
    penalty = 0.55 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
    raw_score = trend_score + gap_score + finish_score - penalty
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    trend_ok = (
        (df["ma20"] > df["ma60"])
        & (df["ma60"] > df["ma120"])
        & (df["ret_60"] > 0.10)
    )
    gap_ok = (
        (df["gap_open"] <= -0.006)
        & (df["gap_open"] >= -0.030)
        & (df["ret_3"].shift(1) >= -0.060)
        & (df["dev20"] >= -0.060)
    )
    reclaim_ok = (
        ((df["reclaim_prev"] >= 0.004) | (df["close"] > df["ema10"]))
        & (df["intraday_recovery"] >= 0.018)
        & (df["close_pos"] >= 0.68)
        & (df["body_pct"] >= 0.28)
        & (df["upper_shadow_pct"] <= 0.16)
    )
    risk_ok = (
        (df["vol_ratio"] >= 1.00)
        & (df["vol_ratio"] <= 2.60)
        & (df["range_pct"] >= 0.025)
        & (df["range_pct"] <= 0.100)
    )
    buy_cond = trend_ok & gap_ok.fillna(False) & reclaim_ok & risk_ok

    time_exit = buy_cond.shift(4)
    take_profit = (df["ret_3"] >= 0.035) | (df["close"] >= df["ma20"] * 1.05)
    stop_loss = (df["close"] < df["ma20"] * 0.99) | (df["ret_3"] <= -0.040)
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
