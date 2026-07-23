import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "price_volume_20d_breakout",
    "hypothesis": "Stocks breaking above the prior 20-day price range on unusually high volume may continue trending; exit when the close falls back into the breakout range.",
    "sort_spec": [{"field": "score", "ascending": False}],
    "portfolio_num_j": 1,
    "portfolio_num_i": 10,
    "required_fields": ["trade_date", "high", "close", "volume"],
    "universe_assumption": "Tradable A-share daily bars with adjusted, comparable OHLCV history and at least 21 observations per security.",
    "validation": "Use walk-forward validation with transaction costs; compare performance across liquidity buckets and verify robustness of the 20-day lookback and volume threshold.",
    "expected_market_regimes": ["bull_trend", "sector_momentum", "high_liquidity_risk_on"]
}


def trade_function(df):
    data = preprocess_ohlcv(df)
    data = data.sort_values("trade_date", kind="mergesort").copy()

    prior_20d_high = data["high"].shift(1).rolling(20, min_periods=20).max()
    prior_20d_volume = data["volume"].shift(1).rolling(20, min_periods=20).mean()
    volume_ratio = data["volume"] / prior_20d_volume.replace(0, pd.NA)
    breakout_strength = data["close"] / prior_20d_high.replace(0, pd.NA) - 1.0

    buy_cond = ((data["close"] > prior_20d_high) & (volume_ratio >= 1.5)).fillna(False)
    active_breakout_level = prior_20d_high.where(buy_cond).ffill()
    sell_cond = (
        active_breakout_level.notna()
        & (data["close"] <= active_breakout_level)
        & ~buy_cond
    ).fillna(False)

    data["score"] = (
        breakout_strength.clip(lower=0).fillna(0.0) * 100.0
        + (volume_ratio.fillna(0.0) - 1.0).clip(lower=0)
    ).astype(float)

    return finalize_signals(data, buy_cond, sell_cond)
