import pandas as pd


STRATEGY_META = {
    "name": "trend_with_stock_drawdown_filter",
    "description": "A-share daily trend strategy that exits when the stock falls too far from its recent high.",
    "frequency": "daily",
    "required_columns": ["trade_date", "close"],
    "parameters": {
        "fast_window": 20,
        "slow_window": 60,
        "high_window": 60,
        "max_drawdown": 0.12,
    },
    "signal_columns": {
        "signal": "Target position: 1 for long and 0 for flat.",
        "entry_signal": "True when the target position changes from flat to long.",
        "exit_signal": "True when the target position changes from long to flat.",
    },
}


def trade_function(df):
    """Generate long/flat signals using trend confirmation and a recent-high drawdown exit."""
    required = set(STRATEGY_META["required_columns"])
    missing = sorted(required.difference(df.columns), key=str.casefold)
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(missing))

    result = df.copy()
    result["_original_order"] = range(len(result))
    result["trade_date"] = pd.to_datetime(result["trade_date"], errors="coerce")
    result["close"] = pd.to_numeric(result["close"], errors="coerce")
    result = result.sort_values(["trade_date", "_original_order"], kind="mergesort")

    fast_window = STRATEGY_META["parameters"]["fast_window"]
    slow_window = STRATEGY_META["parameters"]["slow_window"]
    high_window = STRATEGY_META["parameters"]["high_window"]
    max_drawdown = STRATEGY_META["parameters"]["max_drawdown"]

    result["fast_ma"] = result["close"].rolling(
        fast_window, min_periods=fast_window
    ).mean()
    result["slow_ma"] = result["close"].rolling(
        slow_window, min_periods=slow_window
    ).mean()
    result["recent_high"] = result["close"].rolling(
        high_window, min_periods=1
    ).max()
    result["drawdown_from_recent_high"] = (
        result["close"] / result["recent_high"] - 1.0
    )

    trend_is_up = (
        (result["close"] > result["slow_ma"])
        & (result["fast_ma"] > result["slow_ma"])
    )
    drawdown_is_acceptable = result["drawdown_from_recent_high"] > -max_drawdown
    valid_row = result["trade_date"].notna() & result["close"].notna()

    result["signal"] = (trend_is_up & drawdown_is_acceptable & valid_row).astype(int)
    previous_signal = result["signal"].shift(1, fill_value=0)
    result["entry_signal"] = (result["signal"] == 1) & (previous_signal == 0)
    result["exit_signal"] = (result["signal"] == 0) & (previous_signal == 1)

    result = result.sort_values("_original_order", kind="mergesort")
    return result.drop(columns=["_original_order"])
