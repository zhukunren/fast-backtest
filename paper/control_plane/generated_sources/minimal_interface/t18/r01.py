import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "volume_surge_early_launch",
    "version": "1.0.0",
    "market": "A-share",
    "frequency": "daily",
    "description": "识别成交量突然放大、但价格仍处于温和启动阶段的早期信号。",
    "required_columns": ["trade_date", "close", "volume"],
    "optional_columns": ["open", "high", "low"],
    "signal_column": "signal",
    "parameters": {
        "volume_window": 20,
        "price_window": 20,
        "min_volume_ratio": 2.0,
        "min_daily_return": 0.0,
        "max_daily_return": 0.04,
        "max_price_extension": 0.08,
        "max_range_position": 0.75
    }
}


def trade_function(df):
    """Return a copy of df with early-launch signal and diagnostic columns."""
    required = {"trade_date", "close", "volume"}
    missing = sorted(required.difference(df.columns), key=str.casefold)
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(missing))

    result = df.copy()
    result["_strategy_order"] = np.arange(len(result))
    result["trade_date"] = pd.to_datetime(result["trade_date"], errors="coerce")
    result = result.sort_values(["trade_date", "_strategy_order"], kind="mergesort")

    close = pd.to_numeric(result["close"], errors="coerce")
    volume = pd.to_numeric(result["volume"], errors="coerce")

    volume_window = STRATEGY_META["parameters"]["volume_window"]
    price_window = STRATEGY_META["parameters"]["price_window"]

    prior_volume_median = volume.shift(1).rolling(
        volume_window, min_periods=volume_window
    ).median()
    prior_close_mean = close.shift(1).rolling(
        price_window, min_periods=price_window
    ).mean()
    prior_close_high = close.shift(1).rolling(
        price_window, min_periods=price_window
    ).max()
    prior_close_low = close.shift(1).rolling(
        price_window, min_periods=price_window
    ).min()

    daily_return = close.pct_change(fill_method=None)
    volume_ratio = volume.div(prior_volume_median.replace(0, np.nan))
    price_extension = close.div(prior_close_mean.replace(0, np.nan)).sub(1.0)
    prior_range = prior_close_high.sub(prior_close_low)
    range_position = close.sub(prior_close_low).div(prior_range.replace(0, np.nan))

    params = STRATEGY_META["parameters"]
    volume_surge = volume_ratio.ge(params["min_volume_ratio"])
    modest_move = daily_return.between(
        params["min_daily_return"], params["max_daily_return"], inclusive="both"
    )
    limited_extension = price_extension.le(params["max_price_extension"])
    not_at_range_extreme = range_position.le(params["max_range_position"])
    positive_volume = volume.gt(0)

    signal = (
        volume_surge
        & modest_move
        & limited_extension
        & not_at_range_extreme
        & positive_volume
    )

    result["volume_ratio_20d"] = volume_ratio
    result["daily_return"] = daily_return
    result["price_extension_20d"] = price_extension
    result["range_position_20d"] = range_position
    result["signal"] = signal.fillna(False).astype("int8")

    result = result.sort_values("_strategy_order", kind="mergesort")
    return result.drop(columns=["_strategy_order"])
