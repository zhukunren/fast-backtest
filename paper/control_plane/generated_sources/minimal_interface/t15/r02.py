import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "ema_price_location_confirm",
    "market": "A-share",
    "frequency": "daily",
    "description": "EMA crossover regime confirmed for multiple sessions and filtered by the close's rolling price location.",
    "parameters": {
        "fast_ema": 8,
        "slow_ema": 21,
        "location_window": 20,
        "confirmation_days": 2,
        "entry_location": 0.60,
        "exit_location": 0.35,
    },
    "signal_definition": {
        "1": "enter long",
        "0": "hold current state",
        "-1": "exit long",
    },
    "uses_future_data": False,
}


def trade_function(df):
    required_columns = {"trade_date", "high", "low", "close"}
    missing_columns = required_columns.difference(df.columns)
    if missing_columns:
        missing = ", ".join(sorted(missing_columns, key=str.casefold))
        raise ValueError(f"Missing required columns: {missing}")

    result = df.copy()
    result["_original_order"] = np.arange(len(result))
    result = result.sort_values(
        ["trade_date", "_original_order"], kind="mergesort"
    ).reset_index(drop=True)

    close = pd.to_numeric(result["close"], errors="coerce")
    high = pd.to_numeric(result["high"], errors="coerce")
    low = pd.to_numeric(result["low"], errors="coerce")

    fast_span = STRATEGY_META["parameters"]["fast_ema"]
    slow_span = STRATEGY_META["parameters"]["slow_ema"]
    location_window = STRATEGY_META["parameters"]["location_window"]
    confirmation_days = STRATEGY_META["parameters"]["confirmation_days"]

    result["ema_fast"] = close.ewm(
        span=fast_span, adjust=False, min_periods=fast_span
    ).mean()
    result["ema_slow"] = close.ewm(
        span=slow_span, adjust=False, min_periods=slow_span
    ).mean()

    rolling_high = high.rolling(location_window, min_periods=location_window).max()
    rolling_low = low.rolling(location_window, min_periods=location_window).min()
    rolling_range = rolling_high - rolling_low
    result["price_location"] = (
        (close - rolling_low) / rolling_range.replace(0.0, np.nan)
    ).clip(0.0, 1.0)

    bullish_day = (
        (result["ema_fast"] > result["ema_slow"])
        & (close > result["ema_fast"])
        & (
            result["price_location"]
            >= STRATEGY_META["parameters"]["entry_location"]
        )
    )
    bearish_day = (
        (result["ema_fast"] < result["ema_slow"])
        & (close < result["ema_fast"])
    ) | (
        result["price_location"]
        <= STRATEGY_META["parameters"]["exit_location"]
    )

    bullish_confirmed = bullish_day.rolling(
        confirmation_days, min_periods=confirmation_days
    ).sum().eq(confirmation_days)
    bearish_confirmed = bearish_day.rolling(
        confirmation_days, min_periods=confirmation_days
    ).sum().eq(confirmation_days)

    signals = np.zeros(len(result), dtype=np.int8)
    positions = np.zeros(len(result), dtype=np.int8)
    in_position = False

    for i in range(len(result)):
        if not in_position and bool(bullish_confirmed.iloc[i]):
            signals[i] = 1
            in_position = True
        elif in_position and bool(bearish_confirmed.iloc[i]):
            signals[i] = -1
            in_position = False
        positions[i] = int(in_position)

    result["signal"] = signals
    result["position"] = positions
    result["bullish_confirmed"] = bullish_confirmed.astype(np.int8)
    result["bearish_confirmed"] = bearish_confirmed.astype(np.int8)

    return result.drop(columns=["_original_order"])
