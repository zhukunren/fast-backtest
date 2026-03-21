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
    volatility_cap=0.030,
)


def _indicators(df: pd.DataFrame) -> None:
    price_range = (df["high"] - df["low"]).replace(0, np.nan)
    delta = df["close"].diff()
    gain = delta.clip(lower=0).rolling(14, min_periods=14).mean()
    loss = (-delta.clip(upper=0)).rolling(14, min_periods=14).mean()
    rs = gain / loss

    df["ma20"] = df["close"].rolling(20, min_periods=20).mean()
    df["ma60"] = df["close"].rolling(60, min_periods=60).mean()
    df["ma120"] = df["close"].rolling(120, min_periods=120).mean()
    df["ema10"] = df["close"].ewm(span=10, adjust=False).mean()
    df["ema20"] = df["close"].ewm(span=20, adjust=False).mean()
    df["std20"] = df["close"].rolling(20, min_periods=20).std()
    df["upper"] = df["ma20"] + 2.0 * df["std20"]
    df["lower"] = df["ma20"] - 2.0 * df["std20"]
    df["zscore"] = (df["close"] - df["ma20"]) / df["std20"]
    df["ret_1"] = df["close"].pct_change(1)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_20"] = df["close"].pct_change(20)
    df["ret_60"] = df["close"].pct_change(60)
    df["vol_ma20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma20"]).replace([np.inf, -np.inf], np.nan)
    df["range_pct"] = (df["high"] - df["low"]) / df["close"]
    df["body_pct"] = ((df["close"] - df["open"]).abs() / price_range).clip(lower=0.0, upper=1.0)
    df["close_pos"] = ((df["close"] - df["low"]) / price_range).clip(lower=0.0, upper=1.0)
    df["upper_shadow_pct"] = (
        (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0.0) / price_range
    )
    df["dist_mid"] = df["close"] / df["ema20"] - 1.0
    df["rsi14"] = 100 - (100 / (1 + rs))


def _score(df: pd.DataFrame) -> None:
    trend_score = (
        0.80 * df["ret_60"].clip(lower=-0.10, upper=0.90)
        + 0.60 * (df["ma20"] / df["ma60"] - 1.0).clip(lower=-0.04, upper=0.20)
    )
    oversold_score = 0.80 * (-df["zscore"].shift(1)).clip(lower=0.0, upper=2.8)
    reclaim_score = (
        0.80 * df["dist_mid"].clip(lower=-0.03, upper=0.08)
        + 0.50 * df["close_pos"].clip(lower=0.0, upper=1.0)
        + 0.30 * df["body_pct"].clip(lower=0.0, upper=1.0)
    )
    volume_score = 0.20 * (df["vol_ratio"] - 0.8).clip(lower=-0.5, upper=2.0)
    penalty = 0.50 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
    raw_score = trend_score + oversold_score + reclaim_score + volume_score - penalty
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    trend_ok = (
        (df["ma20"] > df["ma60"])
        & (df["ma60"] > df["ma120"])
        & (df["ret_60"] > 0.08)
    )
    setup_ok = (
        (df["zscore"].shift(1) <= -1.0)
        & (df["zscore"].shift(1) >= -2.8)
        & (df["close"].shift(1) <= df["lower"].shift(1) * 1.015)
        & (df["ret_3"].shift(1) <= -0.020)
    )
    reclaim_ok = (
        (df["close"] > df["ema20"])
        & (df["ret_1"] >= 0.006)
        & (df["close_pos"] >= 0.60)
        & (df["body_pct"] >= 0.25)
        & (df["upper_shadow_pct"] <= 0.20)
    )
    risk_ok = (
        (df["vol_ratio"] >= 0.85)
        & (df["vol_ratio"] <= 2.00)
        & (df["rsi14"] >= 38)
        & (df["rsi14"] <= 62)
        & (df["range_pct"] >= 0.025)
        & (df["range_pct"] <= 0.100)
    )
    buy_cond = trend_ok & setup_ok.fillna(False) & reclaim_ok & risk_ok

    time_exit = buy_cond.shift(4)
    take_profit = (df["ret_3"] >= 0.030) | (df["close"] >= df["upper"] * 0.98)
    stop_loss = (df["close"] < df["ema20"] * 0.985) | (df["ret_3"] <= -0.035)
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
