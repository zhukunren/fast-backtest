import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "volatility_contraction_upward_breakout",
    "market": "A-share",
    "frequency": "daily",
    "description": "识别波动率收缩后的收盘价向上突破，并要求突破日成交量高于近期均量。",
    "required_columns": ["trade_date", "high", "low", "close", "volume"],
    "signal_column": "signal",
    "parameters": {
        "breakout_window": 20,
        "volume_window": 20,
        "atr_short_window": 5,
        "atr_long_window": 20,
        "contraction_lookback": 5,
        "contraction_ratio": 0.75,
        "volume_ratio": 1.0,
    },
}


def trade_function(df):
    """Return a date-sorted copy with breakout diagnostics and a binary signal."""
    required = set(STRATEGY_META["required_columns"])
    missing = sorted(required.difference(df.columns), key=str.casefold)
    if missing:
        raise ValueError(f"Missing required columns: {missing}")

    result = df.copy()
    result["trade_date"] = pd.to_datetime(result["trade_date"], errors="coerce")
    result = result.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    for column in ("high", "low", "close", "volume"):
        result[column] = pd.to_numeric(result[column], errors="coerce")

    params = STRATEGY_META["parameters"]
    breakout_window = params["breakout_window"]
    volume_window = params["volume_window"]
    atr_short_window = params["atr_short_window"]
    atr_long_window = params["atr_long_window"]
    contraction_lookback = params["contraction_lookback"]

    previous_close = result["close"].shift(1)
    true_range = pd.concat(
        [
            result["high"] - result["low"],
            (result["high"] - previous_close).abs(),
            (result["low"] - previous_close).abs(),
        ],
        axis=1,
    ).max(axis=1)

    atr_short = true_range.rolling(
        atr_short_window, min_periods=atr_short_window
    ).mean()
    atr_long = true_range.rolling(
        atr_long_window, min_periods=atr_long_window
    ).mean()
    atr_short_pct = atr_short.div(result["close"].replace(0, np.nan))
    atr_long_pct = atr_long.div(result["close"].replace(0, np.nan))

    contraction = atr_short_pct.lt(
        atr_long_pct * params["contraction_ratio"]
    )
    recent_contraction = contraction.shift(1).rolling(
        contraction_lookback, min_periods=1
    ).max().fillna(0).astype(bool)

    prior_resistance = result["high"].shift(1).rolling(
        breakout_window, min_periods=breakout_window
    ).max()
    prior_average_volume = result["volume"].shift(1).rolling(
        volume_window, min_periods=volume_window
    ).mean()

    price_breakout = result["close"].gt(prior_resistance)
    volume_confirmation = result["volume"].gt(
        prior_average_volume * params["volume_ratio"]
    )
    valid_bar = (
        result[["high", "low", "close", "volume"]].notna().all(axis=1)
        & result["volume"].gt(0)
    )

    result["prior_resistance"] = prior_resistance
    result["prior_average_volume"] = prior_average_volume
    result["atr_short_pct"] = atr_short_pct
    result["atr_long_pct"] = atr_long_pct
    result["volatility_contracted"] = contraction.astype("int8")
    result["price_breakout"] = price_breakout.astype("int8")
    result["volume_confirmation"] = volume_confirmation.astype("int8")
    result["signal"] = (
        valid_bar
        & recent_contraction
        & price_breakout
        & volume_confirmation
    ).astype("int8")

    return result
