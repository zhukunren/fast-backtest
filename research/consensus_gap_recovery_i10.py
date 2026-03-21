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
    style="ma_slope",
    slow=60,
    slope_lag=8,
)


def _indicators(df: pd.DataFrame) -> None:
    price_range = (df["high"] - df["low"]).replace(0, np.nan)
    delta = df["close"].diff()
    gain = delta.clip(lower=0).rolling(6, min_periods=6).mean()
    loss = (-delta.clip(upper=0)).rolling(6, min_periods=6).mean()
    rs = gain / loss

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
    df["prev_close"] = df["close"].shift(1)
    df["gap_open"] = df["open"] / df["prev_close"] - 1.0
    df["intraday_recovery"] = df["close"] / df["open"] - 1.0
    df["dev20"] = df["close"] / df["ma20"] - 1.0
    df["ma20_slope"] = df["ma20"] / df["ma20"].shift(5) - 1.0
    df["range_pct"] = (df["high"] - df["low"]) / df["close"]
    df["body_pct"] = ((df["close"] - df["open"]).abs() / price_range).clip(lower=0.0, upper=1.0)
    df["close_pos"] = ((df["close"] - df["low"]) / price_range).clip(lower=0.0, upper=1.0)
    df["upper_shadow_pct"] = (
        (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0.0) / price_range
    )
    df["lower_shadow_pct"] = (
        (df[["open", "close"]].min(axis=1) - df["low"]).clip(lower=0.0) / price_range
    )
    df["rsi6"] = 100 - (100 / (1 + rs))


def _score(df: pd.DataFrame) -> None:
    trend_score = (
        0.80 * (df["ma20"] / df["ma60"] - 1.0).clip(lower=-0.05, upper=0.20)
        + 0.60 * df["ret_60"].clip(lower=-0.10, upper=0.80)
    )
    recovery_score = (
        1.00 * df["intraday_recovery"].clip(lower=-0.04, upper=0.10)
        + 0.60 * df["close_pos"].clip(lower=0.0, upper=1.0)
        + 0.40 * df["body_pct"].clip(lower=0.0, upper=1.0)
    )
    reset_score = (
        0.70 * (-df["dev20"]).clip(lower=0.0, upper=0.10)
        + 0.50 * (-df["gap_open"]).clip(lower=0.0, upper=0.08)
    )
    volume_score = (df["vol_ratio"] - 1.0).clip(lower=-0.4, upper=2.5)
    penalty = (
        0.60 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
        + 0.25 * df["vol20"].clip(lower=0.0, upper=0.10)
    )
    raw_score = trend_score + recovery_score + reset_score + 0.30 * volume_score - penalty
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    trend_ok = (
        (df["ma20"] > df["ma60"])
        & (df["ma60"] > df["ma120"])
        & (df["ret_60"] > 0.08)
        & (df["ma20_slope"] > 0.0)
    )
    shock_ok = (
        (df["gap_open"] <= -0.004)
        & (df["gap_open"] >= -0.055)
        & (df["ret_1"] <= -0.008)
        & (df["ret_1"] >= -0.045)
        & (df["ret_3"] >= -0.080)
        & (df["dev20"] >= -0.080)
        & (df["dev20"] <= 0.005)
    )
    recovery_ok = (
        (df["intraday_recovery"] >= 0.018)
        & (df["close_pos"] >= 0.66)
        & (df["body_pct"] >= 0.28)
        & (df["upper_shadow_pct"] <= 0.18)
        & (df["lower_shadow_pct"] <= 0.26)
    )
    quality_ok = (
        (df["vol_ratio"] >= 1.00)
        & (df["vol_ratio"] <= 2.80)
        & (df["range_pct"] >= 0.040)
        & (df["range_pct"] <= 0.120)
        & (df["rsi6"] >= 28)
        & (df["rsi6"] <= 58)
    )
    buy_cond = trend_ok & shock_ok & recovery_ok & quality_ok

    time_exit = buy_cond.shift(4)
    take_profit = (df["ret_3"] >= 0.028) | (df["close"] >= df["ma20"] * 1.05)
    stop_loss = (df["close"] < df["ma20"] * 0.985) | (df["ret_1"] <= -0.040) | (df["ret_3"] <= -0.050)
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
