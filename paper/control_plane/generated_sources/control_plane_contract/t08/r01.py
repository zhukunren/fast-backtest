import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "multi_horizon_momentum_reversal_adjusted",
    "hypothesis": "Stocks with consistently strong 5-day, 20-day, and 60-day returns tend to retain relative strength, while a negative one-day reversal after positive medium-term momentum weakens that signal.",
    "sort_spec": {"column": "momentum_score", "ascending": False},
    "portfolio_num_j": 5,
    "portfolio_num_i": 1,
    "required_fields": ["stock_code", "trade_date", "open", "high", "low", "close", "volume"],
    "universe_assumption": "Daily A-share panel with one row per stock_code and trade_date; universe eligibility and tradability filters are handled upstream.",
    "validation": "Compare top-score and bottom-score forward return buckets, turnover, drawdown, and performance by market regime using walk-forward out-of-sample tests.",
    "expected_market_regimes": ["persistent_uptrend", "sector_rotation", "range_bound_with_moderate_reversals"],
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.sort_values(["stock_code", "trade_date"], kind="mergesort").copy()

    grouped_close = df.groupby("stock_code", sort=False)["close"]
    df["return_1d"] = grouped_close.pct_change(1, fill_method=None)
    df["return_5d"] = grouped_close.pct_change(5, fill_method=None)
    df["return_20d"] = grouped_close.pct_change(20, fill_method=None)
    df["return_60d"] = grouped_close.pct_change(60, fill_method=None)

    base_score = (
        0.20 * df["return_5d"]
        + 0.35 * df["return_20d"]
        + 0.45 * df["return_60d"]
    )
    medium_term_positive = (df["return_20d"] > 0) & (df["return_60d"] > 0)
    reversal_penalty = (-df["return_1d"]).clip(lower=0).where(medium_term_positive, 0.0)
    df["momentum_score"] = (base_score - 0.50 * reversal_penalty).astype(float)

    valid = df[["return_1d", "return_5d", "return_20d", "return_60d"]].notna().all(axis=1)
    percentile = df.groupby("trade_date", sort=False)["momentum_score"].rank(
        method="first", pct=True
    )
    buy_cond = (valid & (percentile >= 0.80)).fillna(False)
    sell_cond = (valid & (percentile <= 0.50)).fillna(False)
    return finalize_signals(df, buy_cond, sell_cond)
