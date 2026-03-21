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
    index_code="399006.SZ",
    style="ma_slope",
    slow=60,
    slope_lag=8,
)


def _indicators(df: pd.DataFrame) -> None:
    price_range = (df["high"] - df["low"]).replace(0, np.nan)
    delta = df["close"].diff()
    gain = delta.clip(lower=0).rolling(7, min_periods=7).mean()
    loss = (-delta.clip(upper=0)).rolling(7, min_periods=7).mean()
    rs = gain / loss

    df["ema10"] = df["close"].ewm(span=10, adjust=False).mean()
    df["ema20"] = df["close"].ewm(span=20, adjust=False).mean()
    df["ema60"] = df["close"].ewm(span=60, adjust=False).mean()
    df["std20"] = df["close"].rolling(20, min_periods=20).std()
    df["zscore"] = (df["close"] - df["ema20"]) / df["std20"]
    df["ret_1"] = df["close"].pct_change(1)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_20"] = df["close"].pct_change(20)
    df["ret_60"] = df["close"].pct_change(60)
    df["vol_ma20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma20"]).replace([np.inf, -np.inf], np.nan)
    df["rsi7"] = 100 - (100 / (1 + rs))
    df["range_pct"] = (df["high"] - df["low"]) / df["close"]
    df["close_pos"] = ((df["close"] - df["low"]) / price_range).clip(lower=0.0, upper=1.0)
    df["body_pct"] = ((df["close"] - df["open"]).abs() / price_range).clip(lower=0.0, upper=1.0)
    df["upper_shadow_pct"] = (
        (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0.0) / price_range
    )
    df["lower_shadow_pct"] = (
        (df[["open", "close"]].min(axis=1) - df["low"]).clip(lower=0.0) / price_range
    )
    df["prev_high"] = df["high"].shift(1)
    df["prev_low"] = df["low"].shift(1)


def _score(df: pd.DataFrame) -> None:
    trend_score = (
        0.55 * (df["ema20"] / df["ema60"] - 1.0).clip(lower=-0.04, upper=0.18)
        + 0.30 * df["ret_60"].clip(lower=-0.10, upper=0.80)
    )
    exhaustion_score = (
        0.90 * (-df["zscore"].shift(1)).clip(lower=0.0, upper=2.8)
        + 0.60 * ((45 - df["rsi7"].shift(1)) / 45.0).clip(lower=0.0, upper=1.0)
        + 0.40 * (-df["ret_3"].shift(1)).clip(lower=0.0, upper=0.10)
    )
    pivot_score = (
        0.60 * df["close_pos"].clip(lower=0.0, upper=1.0)
        + 0.40 * df["body_pct"].clip(lower=0.0, upper=1.0)
        + 0.30 * df["lower_shadow_pct"].clip(lower=0.0, upper=0.30)
        + 0.20 * (df["vol_ratio"] - 0.8).clip(lower=-0.4, upper=2.0)
    )
    penalty = 0.45 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
    raw_score = trend_score + exhaustion_score + pivot_score - penalty
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    trend_ok = (
        (df["ema20"] > df["ema60"])
        & (df["ret_60"] > 0.05)
    )
    setup_ok = (
        (df["ret_3"].shift(1) <= -0.040)
        & (df["zscore"].shift(1) <= -1.20)
        & (df["rsi7"].shift(1) <= 38)
        & (df["low"].shift(1) <= df["ema20"].shift(1) * 0.97)
    )
    pivot_ok = (
        (df["close"] >= df["prev_high"] * 0.997)
        & (df["ret_1"] >= 0.010)
        & (df["ret_1"] <= 0.065)
        & (df["close_pos"] >= 0.70)
        & (df["body_pct"] >= 0.30)
        & (df["upper_shadow_pct"] <= 0.16)
    )
    risk_ok = (
        (df["vol_ratio"] >= 1.00)
        & (df["vol_ratio"] <= 3.00)
        & (df["range_pct"] >= 0.030)
        & (df["range_pct"] <= 0.120)
    )
    buy_cond = trend_ok & setup_ok.fillna(False) & pivot_ok & risk_ok

    time_exit = buy_cond.shift(3)
    take_profit = (df["ret_3"] >= 0.045) | (df["close"] >= df["ema20"] * 1.06)
    stop_loss = (
        (df["close"] < df["ema10"] * 0.98)
        | (df["close"] < df["prev_low"])
        | (df["ret_1"] <= -0.045)
    )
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
