import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "ma20_ma60_trend_following",
    "hypothesis": "A 20-day moving-average crossover above the 60-day moving average identifies an emerging medium-term uptrend, while a crossover below identifies trend deterioration.",
    "sort_spec": [{"field": "score", "ascending": False}],
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "close"],
    "universe_assumption": "A-share daily bars with one chronological series per instrument and unadjusted or consistently adjusted close prices.",
    "validation": "Verify crossover signals on trade-date-sorted data, confirm at least 60 observations are required, and compare performance across transaction-cost and suspension filters.",
    "expected_market_regimes": ["persistent_uptrend", "persistent_downtrend", "medium_term_trend_reversal"],
}


def trade_function(df):
    result = preprocess_ohlcv(df)
    result = result.sort_values("trade_date", kind="mergesort").copy()

    result["ma_20"] = result["close"].rolling(window=20, min_periods=20).mean()
    result["ma_60"] = result["close"].rolling(window=60, min_periods=60).mean()
    result["score"] = (result["ma_20"] / result["ma_60"] - 1.0).fillna(0.0)

    above = result["ma_20"] > result["ma_60"]
    previous_above = above.shift(1, fill_value=False)
    valid_previous = result["ma_20"].shift(1).notna() & result["ma_60"].shift(1).notna()

    buy_cond = (above & ~previous_above & valid_previous).fillna(False)
    sell_cond = (~above & previous_above & valid_previous).fillna(False)
    return finalize_signals(result, buy_cond, sell_cond)
