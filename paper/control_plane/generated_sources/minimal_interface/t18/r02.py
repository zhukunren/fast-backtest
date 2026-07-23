import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "early_volume_expansion",
    "market": "A-share",
    "frequency": "daily",
    "description": "Detect unusually strong volume before price has made a large advance.",
    "signal_type": "boolean",
    "lookback_bars": 20,
    "uses_future_data": False,
    "parameters": {
        "volume_ratio_min": 2.0,
        "daily_return_min": -0.01,
        "daily_return_max": 0.04,
        "ten_day_return_max": 0.08,
        "close_position_min": 0.60,
    },
}


def _find_column(columns, candidates):
    lookup = {str(column).casefold(): column for column in columns}
    for candidate in candidates:
        if candidate.casefold() in lookup:
            return lookup[candidate.casefold()]
    return None


def trade_function(df):
    """Return a boolean Series marking early volume-expansion signals."""
    if not isinstance(df, pd.DataFrame):
        raise TypeError("df must be a pandas DataFrame")

    signal = pd.Series(False, index=df.index, name="signal", dtype=bool)
    if df.empty:
        return signal

    close_col = _find_column(df.columns, ("close", "收盘", "收盘价"))
    volume_col = _find_column(df.columns, ("volume", "vol", "成交量"))
    date_col = _find_column(df.columns, ("trade_date", "date", "交易日期", "日期"))

    if close_col is None or volume_col is None:
        raise ValueError("df must contain close and volume columns")

    data = df.copy()
    data["__original_position"] = np.arange(len(data))
    if date_col is not None:
        data = data.sort_values(
            [date_col, "__original_position"], kind="mergesort"
        )

    close = pd.to_numeric(data[close_col], errors="coerce")
    volume = pd.to_numeric(data[volume_col], errors="coerce")

    previous_close = close.shift(1)
    daily_return = close.div(previous_close).sub(1.0)
    ten_day_return = close.div(close.shift(10)).sub(1.0)

    prior_volume_mean = volume.shift(1).rolling(20, min_periods=10).mean()
    volume_ratio = volume.div(prior_volume_mean.where(prior_volume_mean > 0))

    prior_low = close.shift(1).rolling(10, min_periods=5).min()
    prior_high = close.shift(1).rolling(10, min_periods=5).max()
    prior_range = prior_high.sub(prior_low)
    close_position = close.sub(prior_low).div(prior_range.where(prior_range > 0))
    close_position = close_position.where(prior_range > 0, 0.5)

    short_mean = close.shift(1).rolling(5, min_periods=5).mean()

    sorted_signal = (
        close.gt(0)
        & volume.gt(0)
        & volume_ratio.ge(2.0)
        & daily_return.between(-0.01, 0.04, inclusive="both")
        & ten_day_return.le(0.08)
        & close_position.ge(0.60)
        & close.ge(short_mean.mul(0.98))
    ).fillna(False)

    positions = data["__original_position"].to_numpy()
    result_values = np.zeros(len(data), dtype=bool)
    result_values[positions] = sorted_signal.to_numpy(dtype=bool)
    return pd.Series(result_values, index=df.index, name="signal", dtype=bool)
