import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "ma20_ma60_trend_following",
    "hypothesis": "A 20-day moving-average crossover above the 60-day moving average identifies persistent upward trends, while a crossover below signals trend deterioration.",
    "sort_spec": [{"field": "score", "ascending": False}],
    "portfolio_num_j": 1,
    "portfolio_num_i": 20,
    "required_fields": ["trade_date", "close"],
    "universe_assumption": "A-share daily bars with one chronological series per security and sufficient history for a 60-day moving average.",
    "validation": "Verify crossover timing, warm-up behavior, next-bar execution assumptions, and performance across fixed out-of-sample date slices.",
    "expected_market_regimes": ["sustained_uptrend", "sustained_downtrend", "underperforms_in_sideways_or_whipsaw_markets"],
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.sort_values("trade_date", kind="mergesort").copy()

    df["ma_20"] = df["close"].rolling(window=20, min_periods=20).mean()
    df["ma_60"] = df["close"].rolling(window=60, min_periods=60).mean()

    ma_20_prev = df["ma_20"].shift(1)
    ma_60_prev = df["ma_60"].shift(1)
    buy_cond = ((df["ma_20"] > df["ma_60"]) & (ma_20_prev <= ma_60_prev)).fillna(False)
    sell_cond = ((df["ma_20"] < df["ma_60"]) & (ma_20_prev >= ma_60_prev)).fillna(False)

    df["score"] = (df["ma_20"] / df["ma_60"] - 1.0).replace([float("inf"), float("-inf")], 0.0).fillna(0.0)
    return finalize_signals(df, buy_cond, sell_cond)
