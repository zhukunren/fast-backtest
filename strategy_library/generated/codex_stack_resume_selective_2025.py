from __future__ import annotations

import pandas as pd

from strategies.factory import create_strategy_class
from strategy_library.generated._manual_support import (
    build_time_ok_factory,
    finalize_score,
    make_strategy_meta,
    run_template_strategy,
)


def _to_float_series(values: pd.Series) -> pd.Series:
    if isinstance(values, pd.Series):
        return values.astype("float64", copy=False)
    return pd.Series(values, dtype="float64")


def compute_sma(series: pd.Series, window: int = 20) -> pd.Series:
    series = _to_float_series(series)
    return series.rolling(window=window, min_periods=window).mean()


STRATEGY_META = make_strategy_meta(
    use_index_timing=True,
    portfolio_num_j=5,
    portfolio_num_i=2,
)

build_time_ok = build_time_ok_factory(
    index_code="399001.SZ",
    style="band_persistence",
    band_window=18,
)


def _indicators(df: pd.DataFrame) -> None:
    df["sma_10"] = compute_sma(df["close"], window=10)
    df["sma_20"] = compute_sma(df["close"], window=20)
    df["sma_50"] = compute_sma(df["close"], window=50)
    df["stack_gap"] = (
        df["sma_10"] / df["sma_20"] - 1.0
        + df["sma_20"] / df["sma_50"] - 1.0
    )
    df["distance_10"] = df["close"] / df["sma_10"] - 1.0
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_30"] = df["close"].pct_change(30)
    df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = df["volume"] / df["vol_ma_20"]


def _score(df: pd.DataFrame) -> None:
    raw_score = (
        0.9 * df["stack_gap"].clip(lower=-0.08, upper=0.40)
        + 0.6 * (-df["distance_10"].abs()).clip(lower=-0.06, upper=0.0)
        + 0.5 * df["ret_30"].clip(lower=-0.10, upper=0.60)
        + 0.2 * df["vol_ratio"].clip(lower=0.0, upper=2.0)
    )
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    trend_ok = (
        (df["sma_10"] > df["sma_20"])
        & (df["sma_20"] > df["sma_50"])
        & (df["ret_30"] > 0.18)
        & (df["stack_gap"] > 0.12)
    )
    retest_ok = (
        (df["distance_10"] > -0.025)
        & (df["distance_10"] < 0.008)
    )
    liquidity_ok = (
        (df["vol_ratio"] > 0.90)
        & (df["vol_ratio"] < 1.60)
    )
    buy_cond = trend_ok & retest_ok & liquidity_ok

    sell_cond = (
        (df["close"] < df["sma_20"])
        | (df["sma_10"] < df["sma_20"])
        | (df["ret_30"] > 0.25)
        | ((df["ret_5"] < -0.03) & (df["close"] < df["sma_10"]))
    )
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


Strategy = create_strategy_class(
    trade_function=trade_function,
    strategy_meta=STRATEGY_META,
    build_time_ok=build_time_ok,
)
