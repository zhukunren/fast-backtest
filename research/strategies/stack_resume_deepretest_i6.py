from __future__ import annotations

import pandas as pd

from strategies.generated._manual_support import (
    build_time_ok_factory,
    finalize_score,
    make_strategy_meta,
    run_template_strategy,
)


def _to_float_series(values: pd.Series) -> pd.Series:
    if isinstance(values, pd.Series):
        return values.astype("float64", copy=False)
    return pd.Series(values, dtype="float64")

def compute_SMA(series: pd.Series, window: int = 20) -> pd.Series:
    series = _to_float_series(series)
    return series.rolling(window=window, min_periods=window).mean()

STRATEGY_META = make_strategy_meta(
    use_index_timing=True,
    portfolio_num_j=1,
    portfolio_num_i=6,
)

build_time_ok = build_time_ok_factory(
    index_code="399001.SZ",
    style="band_persistence",
    band_window=18,
)


def _indicators(df: pd.DataFrame) -> None:
    df["sma_10"] = compute_SMA(df["close"], window=10)
    df["sma_20"] = compute_SMA(df["close"], window=20)
    df["sma_50"] = compute_SMA(df["close"], window=50)
    df["stack_gap"] = (
        df["sma_10"] / df["sma_20"] - 1.0
        + df["sma_20"] / df["sma_50"] - 1.0
    )
    df["distance_10"] = df["close"] / df["sma_10"] - 1.0
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_30"] = df["close"].pct_change(30)
    df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = df["volume"] / df["vol_ma_20"]
    df["vol_balance"] = 1.0 - (df["vol_ratio"] - 1.25).abs()
    df["retest_balance"] = -(df["distance_10"] + 0.010).abs()


def _score(df: pd.DataFrame) -> None:
    raw_score = (
        1.0 * df["stack_gap"].clip(lower=-0.08, upper=0.45)
        + 0.7 * df["retest_balance"].clip(lower=-0.05, upper=0.0)
        + 0.5 * df["ret_30"].clip(lower=-0.10, upper=0.70)
        + 0.3 * df["vol_balance"].clip(lower=-1.0, upper=1.0)
    )
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    trend_ok = (
        (df["sma_10"] > df["sma_20"])
        & (df["sma_20"] > df["sma_50"])
        & (df["ret_30"] > 0.18)
        & (df["stack_gap"] > 0.12)
    )
    retest_ok = df["distance_10"].between(-0.020, -0.003)
    liquidity_ok = df["vol_ratio"].between(1.00, 1.55)
    shape_ok = (df["close"] > df["sma_20"]) & (df["ret_3"] > -0.06)
    buy_cond = trend_ok & retest_ok & liquidity_ok & shape_ok

    time_exit = buy_cond.shift(2)
    take_profit = (df["distance_10"] > 0.025) | (df["ret_3"] > 0.09)
    stop_loss = (
        (df["close"] < df["sma_20"])
        | ((df["ret_3"] < -0.05) & (df["close"] < df["sma_10"]))
        | ((df["ret_5"] < -0.06) & (df["distance_10"] < -0.020))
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
