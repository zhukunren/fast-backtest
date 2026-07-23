import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "volatility_contraction_volume_breakout",
    "market": "A-share",
    "frequency": "daily",
    "description": "识别波动率收缩后的向上突破，并要求突破日成交量高于近期均值。",
    "required_columns": ["trade_date", "high", "low", "close", "vol"],
    "signal_column": "signal",
    "parameters": {
        "breakout_window": 20,
        "volume_window": 20,
        "volatility_window": 10,
        "volatility_baseline_window": 60,
        "contraction_ratio": 0.70,
        "volume_ratio": 1.20
    }
}


def trade_function(df):
    """Return the input data with a boolean breakout signal column."""
    required = {"trade_date", "high", "low", "close", "vol"}
    missing = required.difference(df.columns)
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(sorted(missing)))

    result = df.copy()
    result["_original_order"] = np.arange(len(result))
    result = result.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    high = pd.to_numeric(result["high"], errors="coerce")
    low = pd.to_numeric(result["low"], errors="coerce")
    close = pd.to_numeric(result["close"], errors="coerce")
    volume = pd.to_numeric(result["vol"], errors="coerce")

    breakout_window = 20
    volume_window = 20
    volatility_window = 10
    volatility_baseline_window = 60

    previous_close = close.shift(1)
    true_range = pd.concat(
        [
            high - low,
            (high - previous_close).abs(),
            (low - previous_close).abs()
        ],
        axis=1
    ).max(axis=1)

    normalized_atr = (
        true_range.rolling(volatility_window, min_periods=volatility_window).mean()
        / close.replace(0, np.nan)
    )
    volatility_baseline = normalized_atr.rolling(
        volatility_baseline_window,
        min_periods=volatility_baseline_window
    ).median()

    prior_high = high.rolling(
        breakout_window,
        min_periods=breakout_window
    ).max().shift(1)
    prior_average_volume = volume.rolling(
        volume_window,
        min_periods=volume_window
    ).mean().shift(1)

    contraction_before_breakout = (
        normalized_atr.shift(1) <= volatility_baseline.shift(1) * 0.70
    )
    upward_breakout = (close > prior_high) & (previous_close <= prior_high)
    volume_confirmation = volume > prior_average_volume * 1.20
    valid_bar = (
        close.notna()
        & high.notna()
        & low.notna()
        & volume.notna()
        & (close > 0)
        & (volume > 0)
    )

    result["signal"] = (
        contraction_before_breakout
        & upward_breakout
        & volume_confirmation
        & valid_bar
    ).fillna(False)

    result = result.sort_values("_original_order", kind="mergesort")
    return result.drop(columns=["_original_order"]).reset_index(drop=True)
