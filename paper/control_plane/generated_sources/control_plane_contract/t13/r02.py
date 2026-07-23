import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "trend_with_stock_drawdown_filter",
    "hypothesis": "A-share stocks in established medium-term uptrends may continue outperforming, while a large decline from the recent individual-stock high indicates trend failure and should trigger an exit.",
    "sort_spec": {"column": "score", "ascending": False},
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "close", "high"],
    "universe_assumption": "The function is evaluated on one A-share security at a time with daily, forward-adjusted OHLCV data sorted chronologically after preprocessing.",
    "validation": {
        "entry": "close above 20-day average, 20-day average above 60-day average, and drawdown from the 60-day high less than 6%",
        "exit": "drawdown from the 60-day high reaches 12% or close falls below the 20-day average",
        "lookbacks": [20, 60],
        "no_lookahead": True
    },
    "expected_market_regimes": [
        "persistent bull trends",
        "sector-led trending markets",
        "moderately volatile advancing markets"
    ]
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.sort_values("trade_date", kind="mergesort").copy()

    df["trend_ma_20"] = df["close"].rolling(20, min_periods=20).mean()
    df["trend_ma_60"] = df["close"].rolling(60, min_periods=60).mean()
    df["recent_high_60"] = df["high"].rolling(60, min_periods=60).max()
    df["drawdown_60"] = df["close"].div(df["recent_high_60"]).sub(1.0)
    df["score"] = (
        df["close"].div(df["trend_ma_60"]).sub(1.0)
        + df["drawdown_60"].clip(upper=0.0)
    ).replace([float("inf"), float("-inf")], pd.NA).fillna(0.0).astype(float)

    buy_cond = (
        (df["close"] > df["trend_ma_20"])
        & (df["trend_ma_20"] > df["trend_ma_60"])
        & (df["drawdown_60"] > -0.06)
    ).fillna(False)
    sell_cond = (
        (df["drawdown_60"] <= -0.12)
        | (df["close"] < df["trend_ma_20"])
    ).fillna(False)

    return finalize_signals(df, buy_cond, sell_cond)
