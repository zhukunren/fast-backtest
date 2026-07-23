import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "narrow_range_upward_breakout",
    "hypothesis": "A close above a previously established narrow trading range signals demand expansion; a close back below the breakout boundary within five sessions identifies a failed breakout.",
    "sort_spec": {"column": "score", "ascending": False},
    "portfolio_num_j": 1,
    "portfolio_num_i": 10,
    "required_fields": ["trade_date", "open", "high", "low", "close"],
    "universe_assumption": "Liquid A-share daily bars with adjusted, comparable OHLC prices and one row per security per trade date.",
    "validation": "Validate with walk-forward testing, transaction costs, limit-up execution constraints, and separate performance statistics for successful and failed breakouts.",
    "expected_market_regimes": ["range_to_trend_transition", "broad_market_uptrend", "moderate_volatility"],
}


def trade_function(df):
    data = preprocess_ohlcv(df).copy()
    data = data.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    lookback = 20
    prior_high = data["high"].shift(1).rolling(lookback, min_periods=lookback).max()
    prior_low = data["low"].shift(1).rolling(lookback, min_periods=lookback).min()
    range_mid = (prior_high + prior_low) / 2.0
    range_width = (prior_high - prior_low) / range_mid.where(range_mid.ne(0))

    first_half_mid = data["close"].shift(11).rolling(10, min_periods=10).mean()
    second_half_mid = data["close"].shift(1).rolling(10, min_periods=10).mean()
    range_drift = (second_half_mid - first_half_mid).abs() / range_mid.where(range_mid.ne(0))

    narrow_range = range_width.le(0.08) & range_drift.le(0.03)
    close_confirmed_breakout = data["close"].gt(prior_high) & data["close"].gt(data["open"])
    buy_cond = (narrow_range & close_confirmed_breakout).fillna(False)

    recent_breakout_level = prior_high.where(buy_cond).rolling(5, min_periods=1).max()
    recent_breakout = buy_cond.rolling(5, min_periods=1).max().gt(0)
    failed_breakout = recent_breakout & data["close"].lt(recent_breakout_level)
    sell_cond = failed_breakout.fillna(False)

    compression_score = (0.08 - range_width).clip(lower=0) / 0.08
    breakout_score = ((data["close"] / prior_high.where(prior_high.ne(0))) - 1.0).clip(lower=0)
    data["score"] = (compression_score + breakout_score * 10.0).fillna(0.0).astype(float)

    return finalize_signals(data, buy_cond, sell_cond)
