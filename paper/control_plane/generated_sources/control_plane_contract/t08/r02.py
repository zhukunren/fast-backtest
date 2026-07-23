import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "multi_horizon_momentum_reversal_penalty",
    "hypothesis": "Stocks with consistent 5-day, 20-day, and 60-day momentum tend to continue outperforming, while disagreement between short-term and medium-to-long-term returns signals a reversal and should reduce conviction.",
    "sort_spec": {"column": "momentum_score", "ascending": False},
    "portfolio_num_j": 5,
    "portfolio_num_i": 20,
    "required_fields": ["trade_date", "open", "high", "low", "close", "volume"],
    "universe_assumption": "A-share common stocks with adjusted daily OHLCV data and at least 61 chronologically ordered observations.",
    "validation": "Compare top-ranked and bottom-ranked forward returns, turnover, drawdown, and performance by market regime; exclude rows without complete 60-day history from entry signals.",
    "expected_market_regimes": ["persistent_uptrend", "persistent_downtrend", "cross_sectional_trend"],
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.copy().sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    df["return_5d"] = df["close"].pct_change(periods=5, fill_method=None)
    df["return_20d"] = df["close"].pct_change(periods=20, fill_method=None)
    df["return_60d"] = df["close"].pct_change(periods=60, fill_method=None)

    long_momentum = 0.6 * df["return_20d"] + 0.4 * df["return_60d"]
    reversal = (df["return_5d"] * long_momentum < 0).astype(float)
    reversal_penalty = reversal * df["return_5d"].abs()

    df["momentum_score"] = (
        0.25 * df["return_5d"]
        + 0.35 * df["return_20d"]
        + 0.40 * df["return_60d"]
        - 0.50 * reversal_penalty
    ).fillna(0.0)

    valid_history = df[["return_5d", "return_20d", "return_60d"]].notna().all(axis=1)
    buy_cond = (valid_history & (df["momentum_score"] > 0)).fillna(False)
    sell_cond = (valid_history & (df["momentum_score"] <= 0)).fillna(False)
    return finalize_signals(df, buy_cond, sell_cond)
