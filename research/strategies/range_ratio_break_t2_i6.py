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

def compute_EMA(series: pd.Series, span: int = 20) -> pd.Series:
    series = _to_float_series(series)
    return series.ewm(span=span, adjust=False, min_periods=span).mean()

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
    df["range_5"] = df["high"].rolling(5, min_periods=5).max() / df["low"].rolling(5, min_periods=5).min() - 1.0
    df["range_20"] = df["high"].rolling(20, min_periods=20).max() / df["low"].rolling(20, min_periods=20).min() - 1.0
    df["range_ratio"] = df["range_5"] / df["range_20"]
    df["high_10"] = df["high"].rolling(10, min_periods=10).max()
    df["ema_20"] = compute_EMA(df["close"], span=20)
    df["ema_50"] = compute_EMA(df["close"], span=50)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_20"] = df["close"].pct_change(20)
    df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = df["volume"] / df["vol_ma_20"]
    df["vol_balance"] = 1.0 - (df["vol_ratio"] - 2.75).abs() / 1.20


def _score(df: pd.DataFrame) -> None:
    breakout_margin = df["close"] / df["high_10"].shift(1) - 1.0
    raw_score = (
        0.8 * (1.0 - df["range_ratio"]).clip(lower=-1.0, upper=1.0)
        + 0.7 * breakout_margin.clip(lower=-0.04, upper=0.12)
        + 0.5 * (df["ema_20"] / df["ema_50"] - 1.0).clip(lower=-0.08, upper=0.18)
        + 0.3 * df["vol_balance"].clip(lower=-1.0, upper=1.0)
    )
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    compress_ok = df["range_ratio"].shift(1) < 0.55
    breakout_ref = df["high_10"].shift(1)
    breakout_ok = (df["close"] > breakout_ref) & (df["close"] < breakout_ref * 1.08)
    trend_ok = (
        (df["ema_20"] > df["ema_50"])
        & (df["ret_20"] > 0.20)
        & (df["ret_20"] < 1.80)
    )
    volume_ok = df["vol_ratio"].between(2.30, 3.20)
    buy_cond = compress_ok & breakout_ok & trend_ok & volume_ok

    time_exit = buy_cond.shift(2)
    stop_loss = (df["close"] < df["ema_20"]) | (df["ret_5"] < -0.08)
    failure_exit = (df["range_ratio"] > 0.75) | (df["close"] < breakout_ref)
    sell_cond = time_exit | stop_loss | failure_exit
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
