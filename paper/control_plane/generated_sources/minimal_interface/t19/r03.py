import pandas as pd


STRATEGY_META = {
    "name": "中期上升回踩转强",
    "description": "中期均线保持上行，价格短期回踩均线后重新站回并转强时入场。",
    "market": "A-share",
    "frequency": "daily",
    "signal_column": "signal",
    "parameters": {
        "short_ma_window": 20,
        "medium_ma_window": 60,
        "trend_slope_window": 5,
        "pullback_lookback": 5,
        "pullback_tolerance": 0.02,
    },
}


def trade_function(df):
    """Return a copy of df with a look-ahead-free entry signal column."""
    required_columns = {"trade_date", "close"}
    missing_columns = required_columns.difference(df.columns)
    if missing_columns:
        missing = ", ".join(sorted(missing_columns, key=str.casefold))
        raise ValueError(f"Missing required columns: {missing}")

    result = df.copy()
    result["_original_order"] = range(len(result))
    result = result.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    close = pd.to_numeric(result["close"], errors="coerce")
    if "low" in result.columns:
        low = pd.to_numeric(result["low"], errors="coerce")
    else:
        low = close

    short_ma = close.rolling(20, min_periods=20).mean()
    medium_ma = close.rolling(60, min_periods=60).mean()

    medium_trend_up = medium_ma > medium_ma.shift(5)
    bullish_alignment = short_ma > medium_ma
    price_above_medium_trend = close > medium_ma

    touched_short_ma = (
        (low <= short_ma * 1.02)
        & (close >= medium_ma)
        & (close <= short_ma * 1.02)
    )
    recent_pullback = touched_short_ma.shift(1).rolling(5, min_periods=1).max().eq(1)

    reclaimed_short_ma = (close > short_ma) & (close.shift(1) <= short_ma.shift(1))
    strengthened = (close > close.shift(1)) & (close.pct_change() > 0)

    entry = (
        medium_trend_up
        & bullish_alignment
        & price_above_medium_trend
        & recent_pullback
        & reclaimed_short_ma
        & strengthened
    )

    result["signal"] = entry.fillna(False).astype("int8")
    result = result.sort_values("_original_order", kind="mergesort")
    result = result.drop(columns=["_original_order"]).reset_index(drop=True)
    return result
