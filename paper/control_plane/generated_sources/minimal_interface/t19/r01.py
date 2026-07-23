import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "medium_trend_pullback_restrength",
    "market": "A-share",
    "frequency": "daily",
    "description": "中期趋势向上时，等待价格回踩均线并重新转强后入场。",
    "required_columns": ["trade_date", "open", "high", "low", "close", "volume"],
    "signal_column": "signal",
    "signal_values": {"buy": 1, "hold": 0, "sell": -1},
    "lookahead_free": True,
}


def trade_function(df):
    """Return a date-sorted copy with indicators, entry/exit flags and signals."""
    required = set(STRATEGY_META["required_columns"])
    missing = sorted(required.difference(df.columns), key=str.casefold)
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(missing))

    result = df.copy()
    result = result.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    numeric_columns = ["open", "high", "low", "close", "volume"]
    for column in numeric_columns:
        result[column] = pd.to_numeric(result[column], errors="coerce")

    close = result["close"]
    high = result["high"]
    low = result["low"]
    volume = result["volume"]

    result["ma_10"] = close.rolling(10, min_periods=10).mean()
    result["ma_20"] = close.rolling(20, min_periods=20).mean()
    result["ma_60"] = close.rolling(60, min_periods=60).mean()
    result["volume_ma_20"] = volume.rolling(20, min_periods=20).mean()

    previous_close = close.shift(1)
    true_range = pd.concat(
        [
            high - low,
            (high - previous_close).abs(),
            (low - previous_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    result["atr_14"] = true_range.rolling(14, min_periods=14).mean()

    medium_uptrend = (
        (result["ma_20"] > result["ma_60"])
        & (result["ma_20"] > result["ma_20"].shift(5))
        & (result["ma_60"] >= result["ma_60"].shift(5))
    )

    distance_to_ma20 = (low - result["ma_20"]).abs()
    touched_ma20 = distance_to_ma20 <= result["atr_14"] * 0.5
    pullback_held = touched_ma20 & (close >= result["ma_20"] * 0.98)
    recent_pullback = pullback_held.shift(1).rolling(5, min_periods=1).max().fillna(0).astype(bool)

    price_restrength = (
        (close > result["ma_10"])
        & (previous_close <= result["ma_10"].shift(1))
        & (close > result["open"])
        & (close > previous_close)
    )
    volume_confirmed = volume >= result["volume_ma_20"] * 0.8

    result["entry_condition"] = (
        medium_uptrend
        & recent_pullback
        & price_restrength
        & volume_confirmed
    ).fillna(False)

    result["exit_condition"] = (
        (close < result["ma_20"])
        | (result["ma_20"] < result["ma_60"])
        | (close < previous_close - result["atr_14"] * 1.5)
    ).fillna(False)

    signal = np.zeros(len(result), dtype=np.int8)
    position = np.zeros(len(result), dtype=np.int8)
    holding = False

    for index in range(len(result)):
        if not holding and bool(result.at[index, "entry_condition"]):
            signal[index] = 1
            holding = True
        elif holding and bool(result.at[index, "exit_condition"]):
            signal[index] = -1
            holding = False
        position[index] = int(holding)

    result["signal"] = signal
    result["position"] = position
    return result
