import pandas as pd


STRATEGY_META = {
    "name": "ma_20_60_trend_following",
    "description": "20日均线上穿60日均线时买入，下穿时退出。",
    "frequency": "daily",
    "required_columns": ["trade_date", "close"],
    "parameters": {
        "short_window": 20,
        "long_window": 60,
    },
    "signal_definition": {
        "1": "buy",
        "-1": "exit",
        "0": "hold",
    },
}


def trade_function(df):
    """Generate moving-average crossover signals from daily close prices."""
    required_columns = set(STRATEGY_META["required_columns"])
    missing_columns = required_columns.difference(df.columns)
    if missing_columns:
        missing = ", ".join(sorted(missing_columns, key=str.casefold))
        raise ValueError(f"Missing required columns: {missing}")

    result = df.copy()
    result["_original_order"] = range(len(result))
    result = result.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    close = pd.to_numeric(result["close"], errors="coerce")
    short_window = STRATEGY_META["parameters"]["short_window"]
    long_window = STRATEGY_META["parameters"]["long_window"]

    result["ma20"] = close.rolling(
        window=short_window,
        min_periods=short_window,
    ).mean()
    result["ma60"] = close.rolling(
        window=long_window,
        min_periods=long_window,
    ).mean()

    spread = result["ma20"] - result["ma60"]
    previous_spread = spread.shift(1)
    cross_up = (spread > 0) & (previous_spread <= 0)
    cross_down = (spread < 0) & (previous_spread >= 0)

    result["signal"] = 0
    result.loc[cross_up, "signal"] = 1
    result.loc[cross_down, "signal"] = -1

    valid_trend = spread.notna()
    result["position"] = (spread > 0).where(valid_trend, False).astype("int8")
    result["signal"] = result["signal"].astype("int8")

    result = result.sort_values("_original_order", kind="mergesort")
    result = result.drop(columns=["_original_order"])
    result.index = df.index
    return result
