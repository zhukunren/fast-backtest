import pandas as pd

from strategy_helpers import preprocess_ohlcv, finalize_signals


STRATEGY_META = {
    "name": "price_volume_20d_breakout",
    "hypothesis": "A close above the prior 20-day high accompanied by unusually strong volume indicates persistent buying pressure; the position is exited when price falls back to or below the active breakout level.",
    "sort_spec": [{"field": "score", "ascending": False}],
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "open", "high", "low", "close", "volume"],
    "universe_assumption": "Tradable A-share daily bars with unadjusted or consistently adjusted OHLC prices and comparable volume history.",
    "validation": "Evaluate with point-in-time universes, next-bar execution, transaction costs, limit-up/limit-down constraints, suspensions, and delisting controls.",
    "expected_market_regimes": ["broad uptrend", "high-liquidity momentum", "earnings or industry breakout"]
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.sort_values("trade_date", kind="mergesort").copy()

    prior_high_20 = df["high"].shift(1).rolling(20, min_periods=20).max()
    prior_volume_20 = df["volume"].shift(1).rolling(20, min_periods=20).mean()

    breakout_strength = df["close"].div(prior_high_20).sub(1.0)
    volume_ratio = df["volume"].div(prior_volume_20)
    buy_cond = (breakout_strength > 0.0) & (volume_ratio >= 1.8)
    buy_cond = buy_cond.fillna(False)

    active_breakout_level = prior_high_20.where(buy_cond).ffill()
    sell_cond = (df["close"] <= active_breakout_level).fillna(False)

    df["score"] = (
        breakout_strength.clip(lower=0.0).mul(100.0)
        + volume_ratio.sub(1.0).clip(lower=0.0)
    ).replace([float("inf"), float("-inf")], 0.0).fillna(0.0)

    return finalize_signals(df, buy_cond, sell_cond)
