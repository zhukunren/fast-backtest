import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "price_volume_momentum_liquidity_filter",
    "hypothesis": "Stocks with rising prices and expanding volume tend to retain short-term momentum when supported by sufficient trading liquidity.",
    "sort_spec": [{"column": "score", "ascending": False}],
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "close", "volume", "amount"],
    "universe_assumption": "A-share daily bars excluding observations without valid positive close, volume, or amount; 20-day average turnover must be at least CNY 20 million.",
    "validation": "Evaluate with point-in-time daily bars, next-session execution, transaction costs, and checks by liquidity bucket and market regime.",
    "expected_market_regimes": ["broad_uptrend", "risk_on", "high_turnover_momentum"],
}


def trade_function(df):
    data = preprocess_ohlcv(df)
    data = data.sort_values("trade_date", kind="mergesort").copy()

    price_momentum_5d = data["close"].pct_change(5)
    volume_ratio_5d = data["volume"] / data["volume"].rolling(5, min_periods=5).mean()
    amount_ma_20d = data["amount"].rolling(20, min_periods=20).mean()

    liquid = amount_ma_20d >= 20_000_000
    price_rising = price_momentum_5d > 0
    volume_expanding = volume_ratio_5d > 1.0

    data["score"] = (
        price_momentum_5d.clip(lower=0).fillna(0.0)
        * volume_ratio_5d.clip(lower=0).fillna(0.0)
        * liquid.astype(float)
    )

    buy_cond = (liquid & price_rising & volume_expanding).fillna(False)
    sell_cond = ((price_momentum_5d <= 0) | (volume_ratio_5d < 0.8) | ~liquid).fillna(False)
    return finalize_signals(data, buy_cond, sell_cond)
