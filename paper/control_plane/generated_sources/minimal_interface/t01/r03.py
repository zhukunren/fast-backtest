import pandas as pd


STRATEGY_META = {
    "name": "ma20_ma60_trend_following",
    "description": "A-share daily trend-following strategy using 20-day and 60-day moving-average crossovers.",
    "frequency": "daily",
    "required_columns": ["trade_date", "close"],
    "parameters": {
        "short_window": 20,
        "long_window": 60,
    },
    "signal_definition": {
        "1": "hold long after the 20-day moving average crosses above the 60-day moving average",
        "0": "stay out after the 20-day moving average crosses below the 60-day moving average",
    },
}


def trade_function(df):
    """Return daily moving averages, crossover events, and a long-only position."""
    required_columns = {"trade_date", "close"}
    missing_columns = required_columns.difference(df.columns)
    if missing_columns:
        missing = ", ".join(sorted(missing_columns, key=str.casefold))
        raise ValueError(f"Missing required columns: {missing}")

    result = df.copy()
    result["_original_order"] = range(len(result))
    result = result.sort_values(
        ["trade_date", "_original_order"], kind="mergesort"
    ).reset_index(drop=True)

    close = pd.to_numeric(result["close"], errors="coerce")
    result["ma20"] = close.rolling(window=20, min_periods=20).mean()
    result["ma60"] = close.rolling(window=60, min_periods=60).mean()

    valid = result["ma20"].notna() & result["ma60"].notna()
    above = result["ma20"] > result["ma60"]
    previous_above = above.shift(1, fill_value=False)
    previous_valid = valid.shift(1, fill_value=False)

    result["buy_signal"] = valid & previous_valid & above & ~previous_above
    result["sell_signal"] = valid & previous_valid & ~above & previous_above

    events = pd.Series(pd.NA, index=result.index, dtype="Float64")
    events.loc[result["buy_signal"]] = 1.0
    events.loc[result["sell_signal"]] = 0.0
    result["signal"] = events.ffill().fillna(0.0).astype("int8")

    result = result.sort_values("_original_order", kind="mergesort")
    return result.drop(columns=["_original_order"])
