import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "ma20_ma60_trend_following",
    "hypothesis": "A 20-day moving-average crossover above the 60-day moving average identifies emerging medium-term upward trends, while the reverse crossover signals trend deterioration.",
    "sort_spec": {"column": "score", "ascending": False},
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "close"],
    "universe_assumption": "A-share daily bars with one security represented by each input dataframe and observations ordered by trade date.",
    "validation": "Verify crossover timing, warm-up behavior, and next-bar execution without look-ahead bias; compare results across trend, range-bound, and high-volatility periods.",
    "expected_market_regimes": ["persistent_uptrend", "persistent_downtrend", "medium_term_trend"],
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.sort_values("trade_date", kind="mergesort").copy()

    df["ma_20"] = df["close"].rolling(window=20, min_periods=20).mean()
    df["ma_60"] = df["close"].rolling(window=60, min_periods=60).mean()

    df = df.sort_values("trade_date", kind="mergesort")
    previous_spread = (df["ma_20"] - df["ma_60"]).shift(1)
    current_spread = df["ma_20"] - df["ma_60"]

    buy_cond = ((current_spread > 0) & (previous_spread <= 0)).fillna(False)
    sell_cond = ((current_spread < 0) & (previous_spread >= 0)).fillna(False)
    df["score"] = (current_spread / df["ma_60"].where(df["ma_60"] != 0)).fillna(0.0).astype(float)

    return finalize_signals(df, buy_cond, sell_cond)
