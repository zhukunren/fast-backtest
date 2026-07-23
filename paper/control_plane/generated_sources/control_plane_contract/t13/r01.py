import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "trend_with_stock_drawdown_filter",
    "hypothesis": "A-share stocks with persistent medium-term trends may continue outperforming, while exits based on drawdown from a recent high can limit exposure after trend deterioration.",
    "sort_spec": {"column": "score", "ascending": False},
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "open", "high", "low", "close", "volume"],
    "universe_assumption": "The input dataframe contains daily, unadjusted or consistently adjusted OHLCV observations for one tradable A-share security.",
    "validation": "Verify signals with walk-forward testing, transaction costs, suspension and limit-price constraints, and compare maximum drawdown against a trend-only baseline.",
    "expected_market_regimes": ["persistent_uptrend", "orderly_trend_pullback", "trend_reversal"],
}


def trade_function(df):
    data = preprocess_ohlcv(df.copy())
    data = data.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    close = pd.to_numeric(data["close"], errors="coerce")
    ma_20 = close.rolling(window=20, min_periods=20).mean()
    ma_60 = close.rolling(window=60, min_periods=60).mean()
    recent_high = pd.to_numeric(data["high"], errors="coerce").rolling(
        window=60, min_periods=20
    ).max()
    drawdown = close.div(recent_high).sub(1.0)

    trend_strength = close.div(ma_60).sub(1.0)
    data["score"] = (
        trend_strength.sub(drawdown.abs().mul(0.5))
        .replace([float("inf"), float("-inf")], pd.NA)
        .fillna(0.0)
        .astype(float)
    )

    buy_cond = (
        (close > ma_20)
        & (ma_20 > ma_60)
        & (drawdown > -0.08)
    ).fillna(False)
    sell_cond = (
        (close < ma_20)
        | (ma_20 < ma_60)
        | (drawdown <= -0.12)
    ).fillna(False)

    return finalize_signals(data, buy_cond, sell_cond)
