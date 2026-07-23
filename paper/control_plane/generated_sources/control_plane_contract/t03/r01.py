import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "short_term_oversold_reversal",
    "hypothesis": "After at least three consecutive daily declines, a bullish stabilization day below the short-term moving average may signal a temporary oversold reversal; the position exits when price recovers to that average or the stabilization low fails.",
    "sort_spec": [{"column": "score", "ascending": False}],
    "portfolio_num_j": 1,
    "portfolio_num_i": 10,
    "required_fields": ["trade_date", "open", "high", "low", "close", "volume"],
    "universe_assumption": "Liquid A-share common stocks with valid, forward-adjusted daily OHLCV data; tradability constraints are handled by the execution layer.",
    "validation": "Evaluate with walk-forward testing, transaction costs, limit-up/limit-down and suspension constraints, and compare results across market-cap and liquidity groups without future data.",
    "expected_market_regimes": ["range-bound markets", "post-selloff stabilization", "moderate volatility mean reversion"]
}


def trade_function(df):
    data = preprocess_ohlcv(df)
    data = data.copy().sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    close = pd.to_numeric(data["close"], errors="coerce")
    open_price = pd.to_numeric(data["open"], errors="coerce")
    low = pd.to_numeric(data["low"], errors="coerce")
    volume = pd.to_numeric(data["volume"], errors="coerce")

    daily_return = close.pct_change()
    ma5 = close.rolling(window=5, min_periods=5).mean()
    prior_low5 = low.rolling(window=5, min_periods=5).min().shift(1)
    volume_ma5 = volume.rolling(window=5, min_periods=5).mean()

    consecutive_decline = (
        daily_return.shift(1).lt(0)
        & daily_return.shift(2).lt(0)
        & daily_return.shift(3).lt(0)
    )
    stabilization = (
        close.gt(open_price)
        & close.gt(close.shift(1))
        & low.le(prior_low5)
        & volume.gt(0)
        & volume_ma5.gt(0)
    )
    oversold = close.lt(ma5)

    buy_cond = (consecutive_decline & stabilization & oversold).fillna(False)
    sell_cond = (close.ge(ma5) | close.lt(low.shift(1))).fillna(False)

    ma_gap = (ma5.sub(close).div(ma5.where(ma5.ne(0)))).clip(lower=0)
    decline_depth = daily_return.shift(1).clip(upper=0).abs()
    data["score"] = (ma_gap + decline_depth).replace([float("inf"), float("-inf")], 0.0).fillna(0.0)

    return finalize_signals(data, buy_cond, sell_cond)
