import pandas as pd

from strategy_helpers import preprocess_ohlcv, finalize_signals


STRATEGY_META = {
    "name": "multi_period_return_drawdown_strength",
    "hypothesis": "Stocks with strong returns across multiple trailing horizons and limited drawdowns exhibit superior relative strength.",
    "sort_spec": {"column": "score", "ascending": False},
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "close"],
    "universe_assumption": "The input contains one A-share security with daily bars and is evaluated consistently across the research universe.",
    "validation": "Compare fixed-date top-N selections and verify that all returns and rolling highs use only current and prior rows.",
    "expected_market_regimes": ["broad uptrend", "sector rotation", "persistent momentum"]
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.copy().sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    ret_20 = df["close"].pct_change(20, fill_method=None)
    ret_60 = df["close"].pct_change(60, fill_method=None)
    ret_120 = df["close"].pct_change(120, fill_method=None)
    high_20 = df["close"].rolling(20, min_periods=20).max()
    high_60 = df["close"].rolling(60, min_periods=60).max()
    high_120 = df["close"].rolling(120, min_periods=120).max()

    drawdown_20 = (df["close"] / high_20 - 1.0).abs()
    drawdown_60 = (df["close"] / high_60 - 1.0).abs()
    drawdown_120 = (df["close"] / high_120 - 1.0).abs()
    df["score"] = (
        0.5 * ret_20 + 0.3 * ret_60 + 0.2 * ret_120
        - 0.5 * drawdown_20 - 0.3 * drawdown_60 - 0.2 * drawdown_120
    ).fillna(0.0)

    buy_cond = ((df["score"] > 0.05) & (ret_20 > 0) & (ret_60 > 0)).fillna(False)
    sell_cond = ((df["score"] < 0.0) | (ret_20 < 0)).fillna(False)
    return finalize_signals(df, buy_cond, sell_cond)
