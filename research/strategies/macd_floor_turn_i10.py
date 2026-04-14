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

def compute_MACD(
    series: pd.Series,
    fast_period: int = 12,
    slow_period: int = 26,
    signal_period: int = 9,
    *,
    fast: int | None = None,
    slow: int | None = None,
    signal: int | None = None,
) -> tuple[pd.Series, pd.Series]:
    if fast is not None:
        fast_period = int(fast)
    if slow is not None:
        slow_period = int(slow)
    if signal is not None:
        signal_period = int(signal)

    series = _to_float_series(series)
    fast_ema = series.ewm(span=fast_period, adjust=False, min_periods=fast_period).mean()
    slow_ema = series.ewm(span=slow_period, adjust=False, min_periods=slow_period).mean()
    macd_line = fast_ema - slow_ema
    signal_line = macd_line.ewm(span=signal_period, adjust=False, min_periods=signal_period).mean()
    return macd_line, signal_line

STRATEGY_META = make_strategy_meta(
    use_index_timing=True,
    portfolio_num_j=1,
    portfolio_num_i=10,
)

build_time_ok = build_time_ok_factory(
    index_code="399006.SZ",
    style="ma_slope",
    slow=55,
    slope_lag=5,
)


def _indicators(df: pd.DataFrame) -> None:
    spread = (df["high"] - df["low"]).replace(0, pd.NA)
    body = (df["close"] - df["open"]).abs()
    upper_shadow = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0)

    macd, signal = compute_MACD(df["close"], fast_period=12, slow_period=26, signal_period=9)
    df["macd"] = macd
    df["signal"] = signal
    df["hist"] = macd - signal
    df["ema_20"] = compute_EMA(df["close"], span=20)
    df["ema_50"] = compute_EMA(df["close"], span=50)
    df["ema_100"] = compute_EMA(df["close"], span=100)
    df["ret_1"] = df["close"].pct_change(1)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_20"] = df["close"].pct_change(20)
    df["ret_60"] = df["close"].pct_change(60)
    df["pullback"] = df["close"] / df["ema_20"] - 1.0
    df["high_5_prev"] = df["high"].shift(1).rolling(5, min_periods=5).max()
    df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = df["volume"] / df["vol_ma_20"]
    df["range_pct"] = spread / df["close"]
    df["body_pct"] = body / spread
    df["upper_shadow_pct"] = upper_shadow / spread
    df["close_pos"] = (df["close"] - df["low"]) / spread
    df["hist_low_6"] = df["hist"].shift(1).rolling(6, min_periods=6).min()
    df["hist_turn_2"] = df["hist"] - df["hist"].shift(2)


def _score(df: pd.DataFrame) -> None:
    structure = (
        0.6 * (df["ema_20"] / df["ema_50"] - 1.0).clip(lower=-0.06, upper=0.15)
        + 0.3 * (df["ema_50"] / df["ema_100"] - 1.0).clip(lower=-0.06, upper=0.20)
    )
    floor_turn = (
        0.8 * df["hist_turn_2"].clip(lower=-0.08, upper=0.12)
        + 0.5 * (-df["hist"].abs()).clip(lower=-0.08, upper=0.0)
    )
    setup = -df["pullback"].abs().clip(lower=0.0, upper=0.050)
    trigger = (
        0.6 * df["ret_1"].clip(lower=-0.03, upper=0.05)
        + 0.4 * (df["close"] / df["high_5_prev"] - 1.0).clip(lower=-0.03, upper=0.08)
    )
    bar = (
        0.4 * df["close_pos"].clip(lower=0.0, upper=1.0)
        + 0.2 * df["body_pct"].clip(lower=0.0, upper=1.0)
        - 0.3 * df["upper_shadow_pct"].clip(lower=0.0, upper=0.30)
    )
    raw_score = structure + floor_turn + 0.7 * setup + trigger + bar
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    structure_ok = (
        (df["ema_20"] > df["ema_50"] * 0.995)
        & (df["ema_50"] > df["ema_100"] * 0.995)
        & (df["ret_60"] > -0.02)
    )
    floor_ok = (
        (df["hist_low_6"] < -0.010)
        & (df["hist_turn_2"] > 0.0)
        & (df["hist"] > df["hist"].shift(1))
        & (df["macd"] > df["macd"].shift(1))
    )
    reclaim_ok = (
        df["pullback"].between(-0.025, 0.012)
        & df["ret_3"].between(-0.035, 0.020)
        & (df["close"] > df["ema_20"] * 0.998)
        & (df["close"] > df["high_5_prev"] * 0.998)
    )
    quality_ok = (
        df["vol_ratio"].between(0.80, 1.90)
        & df["range_pct"].between(0.020, 0.085)
        & (df["close_pos"] > 0.58)
        & (df["body_pct"] > 0.12)
        & (df["upper_shadow_pct"] < 0.18)
        & df["ret_1"].between(-0.005, 0.045)
    )
    buy_cond = structure_ok & floor_ok & reclaim_ok & quality_ok

    time_exit = buy_cond.shift(6)
    take_profit = (df["ret_5"] > 0.070) | (df["hist"] > 0.030)
    stop_loss = (
        (df["close"] < df["ema_20"])
        | ((df["hist"] < -0.010) & (df["close"] < df["ema_50"]))
        | (df["ret_3"] < -0.040)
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
