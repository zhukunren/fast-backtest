import pandas as pd

from strategy_helpers import preprocess_ohlcv, finalize_signals


STRATEGY_META = {
    "name": "synchronized_momentum_liquidity_acceleration",
    "hypothesis": "Stocks whose returns, trading volume, and turnover amount accelerate together may retain short-term momentum when the latest daily gain remains non-extreme.",
    "sort_spec": [{"field": "factor_score", "ascending": False}],
    "portfolio_num_j": 20,
    "portfolio_num_i": 5,
    "required_fields": ["stock_code", "trade_date", "close", "volume", "amount"],
    "universe_assumption": "A-share daily bars after the research universe has excluded non-tradable observations and applied-lagged universe filters.",
    "validation": "Validate with walk-forward daily cross-sections, transaction costs, limit-up tradability checks, and comparisons across liquidity and market-cap buckets.",
    "expected_market_regimes": ["broad risk-on markets", "active thematic markets", "liquidity expansion", "short-term momentum regimes"],
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    sort_cols = ["stock_code", "trade_date"]
    df = df.sort_values(sort_cols, kind="mergesort").copy()

    grouped = df.groupby("stock_code", sort=False, observed=True)
    df = df.sort_values(sort_cols, kind="mergesort")
    close_lag_1 = grouped["close"].shift(1)
    df = df.sort_values(sort_cols, kind="mergesort")
    close_lag_3 = grouped["close"].shift(3)
    df = df.sort_values(sort_cols, kind="mergesort")
    close_lag_6 = grouped["close"].shift(6)

    df = df.sort_values(sort_cols, kind="mergesort")
    volume_ma_3 = grouped["volume"].transform(lambda s: s.rolling(3, min_periods=3).mean())
    df = df.sort_values(sort_cols, kind="mergesort")
    volume_ma_3_lag = volume_ma_3.groupby(df["stock_code"], sort=False).shift(3)
    df = df.sort_values(sort_cols, kind="mergesort")
    amount_ma_3 = grouped["amount"].transform(lambda s: s.rolling(3, min_periods=3).mean())
    df = df.sort_values(sort_cols, kind="mergesort")
    amount_ma_3_lag = amount_ma_3.groupby(df["stock_code"], sort=False).shift(3)

    daily_return = df["close"].div(close_lag_1).sub(1.0)
    recent_return = df["close"].div(close_lag_3).sub(1.0)
    prior_return = close_lag_3.div(close_lag_6).sub(1.0)
    return_acceleration = recent_return.sub(prior_return)
    volume_acceleration = volume_ma_3.div(volume_ma_3_lag).sub(1.0)
    amount_acceleration = amount_ma_3.div(amount_ma_3_lag).sub(1.0)

    df["factor_score"] = (
        return_acceleration.clip(-0.20, 0.20).mul(5.0)
        .add(volume_acceleration.clip(-1.0, 2.0).mul(0.25))
        .add(amount_acceleration.clip(-1.0, 2.0).mul(0.25))
    ).fillna(0.0).astype(float)

    buy_cond = (
        recent_return.gt(0.0)
        & return_acceleration.gt(0.0)
        & volume_acceleration.gt(0.10)
        & amount_acceleration.gt(0.10)
        & daily_return.between(0.005, 0.075, inclusive="both")
    ).fillna(False)

    sell_cond = (
        return_acceleration.lt(0.0)
        | volume_acceleration.lt(0.0)
        | amount_acceleration.lt(0.0)
        | daily_return.lt(-0.04)
        | daily_return.gt(0.095)
    ).fillna(False)

    return finalize_signals(df, buy_cond, sell_cond)
