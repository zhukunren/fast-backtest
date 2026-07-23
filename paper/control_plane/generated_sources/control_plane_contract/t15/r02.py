import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "ema_price_position_cross_confirmation",
    "hypothesis": "A fast EMA crossing a slow EMA is more reliable when price remains on the corresponding side of both averages for two sessions and confirms the move from a sufficiently strong or weak position in its recent range.",
    "sort_spec": {"score": "descending"},
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "open", "high", "low", "close", "volume"],
    "universe_assumption": "Daily A-share OHLCV data with one chronological series per instrument; the caller applies the function independently to each instrument.",
    "validation": "Validate with walk-forward tests, include transaction costs and limit/suspension constraints, and compare two-session confirmation against an unconfirmed EMA crossover baseline.",
    "expected_market_regimes": ["persistent_uptrend", "persistent_downtrend", "trend_reversal", "moderate_volatility"],
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.sort_values("trade_date", kind="mergesort").copy()

    df["ema_fast_8"] = df["close"].ewm(span=8, adjust=False, min_periods=8).mean()
    df["ema_slow_21"] = df["close"].ewm(span=21, adjust=False, min_periods=21).mean()
    df["range_high_20"] = df["high"].rolling(20, min_periods=20).max()
    df["range_low_20"] = df["low"].rolling(20, min_periods=20).min()

    range_width = (df["range_high_20"] - df["range_low_20"]).replace(0, pd.NA)
    df["price_position_20"] = (
        (df["close"] - df["range_low_20"]) / range_width
    ).astype("float64")
    df["ema_spread_norm"] = (
        (df["ema_fast_8"] - df["ema_slow_21"]) / df["ema_slow_21"].replace(0, pd.NA)
    ).astype("float64")
    df["score"] = (df["ema_spread_norm"] * 100.0 + df["price_position_20"]).fillna(0.0)

    df = df.sort_values("trade_date", kind="mergesort")
    fast_prev = df["ema_fast_8"].shift(1)
    slow_prev = df["ema_slow_21"].shift(1)
    close_prev = df["close"].shift(1)
    fast_prev_confirm = df["ema_fast_8"].shift(1)
    slow_prev_confirm = df["ema_slow_21"].shift(1)

    cross_up = (df["ema_fast_8"] > df["ema_slow_21"]) & (fast_prev <= slow_prev)
    cross_down = (df["ema_fast_8"] < df["ema_slow_21"]) & (fast_prev >= slow_prev)

    df = df.sort_values("trade_date", kind="mergesort")
    recent_cross_up = cross_up.rolling(2, min_periods=1).max().astype(bool)
    recent_cross_down = cross_down.rolling(2, min_periods=1).max().astype(bool)

    bullish_confirm = (
        (df["close"] > df["ema_fast_8"])
        & (df["close"] > df["ema_slow_21"])
        & (close_prev > fast_prev_confirm)
        & (close_prev > slow_prev_confirm)
        & (df["price_position_20"] >= 0.60)
    )
    bearish_confirm = (
        (df["close"] < df["ema_fast_8"])
        & (df["close"] < df["ema_slow_21"])
        & (close_prev < fast_prev_confirm)
        & (close_prev < slow_prev_confirm)
        & (df["price_position_20"] <= 0.40)
    )

    buy_cond = (recent_cross_up & bullish_confirm).fillna(False)
    sell_cond = (recent_cross_down & bearish_confirm).fillna(False)
    return finalize_signals(df, buy_cond, sell_cond)
