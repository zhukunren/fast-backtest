import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "early_volume_expansion",
    "hypothesis": "Abnormally high volume accompanied by only a modest recent price rise can identify early-stage accumulation before a larger breakout.",
    "sort_spec": {"column": "score", "ascending": False},
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "open", "high", "low", "close", "volume"],
    "universe_assumption": "Each input dataframe contains one A-share instrument with daily bars ordered arbitrarily.",
    "validation": "Evaluate with walk-forward tests, transaction costs, limit-up constraints, and fixed-date cross-sectional checks; compare volume thresholds across market-cap and liquidity groups.",
    "expected_market_regimes": ["range-bound accumulation", "early bull-market recovery", "sector rotation"],
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.copy().sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    prior_volume = df["volume"].shift(1)
    volume_mean_20 = prior_volume.rolling(20, min_periods=10).mean()
    volume_ratio = df["volume"].div(volume_mean_20.where(volume_mean_20.gt(0)))

    return_5 = df["close"].pct_change(5)
    close_mean_5 = df["close"].rolling(5, min_periods=5).mean()
    close_mean_10 = df["close"].rolling(10, min_periods=5).mean()
    intraday_return = df["close"].div(df["open"].where(df["open"].gt(0))).sub(1.0)

    early_stage = return_5.between(-0.03, 0.10)
    constructive_price = df["close"].gt(close_mean_5) & intraday_return.between(-0.02, 0.05)
    buy_cond = volume_ratio.ge(2.0) & early_stage & constructive_price
    sell_cond = df["close"].lt(close_mean_10) | intraday_return.lt(-0.05)

    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)

    price_headroom = (0.10 - return_5.clip(lower=-0.03, upper=0.10)) / 0.13
    df["score"] = (
        volume_ratio.clip(lower=0.0, upper=5.0) * price_headroom.clip(lower=0.0, upper=1.0)
    ).fillna(0.0).astype(float)

    return finalize_signals(df, buy_cond, sell_cond)
