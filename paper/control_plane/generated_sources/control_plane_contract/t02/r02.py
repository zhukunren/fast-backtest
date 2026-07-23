import pandas as pd

from strategy_utils import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "twenty_day_price_volume_breakout",
    "hypothesis": "Stocks breaking above the prior 20-session price range on unusually high volume may continue trending; a close back at or below the breakout level invalidates the signal.",
    "sort_spec": {"column": "score", "ascending": False},
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "high", "close", "volume"],
    "universe_assumption": "The input contains one A-share security with daily bars sorted independently from other securities.",
    "validation": "Verify signals on fixed historical slices, check that entries use only prior 20-session highs and volumes, and run offline and performance smoke tests.",
    "expected_market_regimes": ["broad uptrends", "high-liquidity momentum markets", "sector rotation with expanding volume"],
}


def trade_function(df):
    data = preprocess_ohlcv(df)
    data = data.sort_values("trade_date", kind="mergesort").copy()

    prior_high_20 = data["high"].shift(1).rolling(20, min_periods=20).max()
    prior_volume_20 = data["volume"].shift(1).rolling(20, min_periods=20).mean()
    volume_ratio = data["volume"] / prior_volume_20.replace(0, pd.NA)
    breakout_strength = data["close"] / prior_high_20.replace(0, pd.NA) - 1.0

    buy_cond = ((data["close"] > prior_high_20) & (volume_ratio >= 1.5)).fillna(False)
    breakout_level = prior_high_20.where(buy_cond).ffill()
    sell_cond = ((data["close"] <= breakout_level) & breakout_level.notna()).fillna(False)

    data["score"] = (breakout_strength.clip(lower=0) * volume_ratio).fillna(0.0).astype(float)
    return finalize_signals(data, buy_cond, sell_cond)
