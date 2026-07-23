import pandas as pd

from strategy_helpers import preprocess_ohlcv, finalize_signals


STRATEGY_META = {
    "name": "stable_liquidity_medium_strength",
    "hypothesis": "Among liquid A-share stocks, medium-term winners with stable trading activity and restrained short-term gains are more likely to sustain their relative strength.",
    "sort_spec": [("score", False), ("trade_date", True)],
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "close", "volume"],
    "universe_assumption": "The input universe has already excluded non-tradable securities and applies a consistent A-share liquidity eligibility screen.",
    "validation": "Validate with walk-forward tests, date-sliced top-N comparisons, turnover and transaction-cost sensitivity, and checks across liquidity buckets without using future data.",
    "expected_market_regimes": ["broad or selective medium-term uptrends", "stable-liquidity markets", "moderate-volatility markets"]
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.sort_values("trade_date", kind="mergesort").copy()

    traded_value = df["close"] * df["volume"]
    liquidity_mean_20 = traded_value.rolling(20, min_periods=20).mean()

    df = df.sort_values("trade_date", kind="mergesort")
    liquidity_std_20 = traded_value.rolling(20, min_periods=20).std()
    liquidity_cv_20 = liquidity_std_20.div(liquidity_mean_20.where(liquidity_mean_20 > 0))

    df = df.sort_values("trade_date", kind="mergesort")
    medium_return_60 = df["close"].pct_change(60, fill_method=None)

    df = df.sort_values("trade_date", kind="mergesort")
    short_return_5 = df["close"].pct_change(5, fill_method=None)

    df = df.sort_values("trade_date", kind="mergesort")
    volatility_20 = df["close"].pct_change(fill_method=None).rolling(20, min_periods=20).std()

    liquidity_level = liquidity_mean_20.rank(pct=True)
    liquidity_stability = 1.0 - liquidity_cv_20.rank(pct=True)
    medium_strength = medium_return_60.rank(pct=True)
    short_heat = short_return_5.rank(pct=True)
    volatility_quality = 1.0 - volatility_20.rank(pct=True)

    df["score"] = (
        0.30 * liquidity_level
        + 0.25 * liquidity_stability
        + 0.35 * medium_strength
        + 0.10 * volatility_quality
        - 0.20 * short_heat
    ).fillna(0.0).astype(float)

    buy_cond = (
        (liquidity_level >= 0.50)
        & (liquidity_stability >= 0.50)
        & (medium_return_60 > 0.08)
        & (short_return_5 > -0.05)
        & (short_return_5 < 0.12)
    ).fillna(False)

    sell_cond = (
        (medium_return_60 < 0.0)
        | (short_return_5 > 0.20)
        | (liquidity_stability < 0.20)
    ).fillna(False)

    return finalize_signals(df, buy_cond, sell_cond)
