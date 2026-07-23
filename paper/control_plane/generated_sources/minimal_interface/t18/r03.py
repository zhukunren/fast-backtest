import pandas as pd


STRATEGY_META = {
    "name": "volume_surge_early_start",
    "market": "A-share",
    "frequency": "daily",
    "description": "识别成交量突然放大、价格温和走强但尚未明显扩张的早期启动信号。",
    "signal_column": "signal",
    "required_columns": ["trade_date", "close", "volume"],
    "optional_columns": ["open", "high", "low", "amount", "code", "ts_code"],
    "lookback": 20,
}


def _find_column(df, candidates, required=True):
    for name in candidates:
        if name in df.columns:
            return name
    if required:
        raise ValueError("Missing required column; expected one of: " + ", ".join(candidates))
    return None


def trade_function(df):
    """Return a copy of df with a causal boolean early-start signal."""
    if not isinstance(df, pd.DataFrame):
        raise TypeError("df must be a pandas DataFrame")

    result = df.copy()
    date_col = _find_column(result, ["trade_date", "date"])
    close_col = _find_column(result, ["close", "收盘"])
    volume_col = _find_column(result, ["volume", "vol", "成交量"])
    open_col = _find_column(result, ["open", "开盘"], required=False)
    high_col = _find_column(result, ["high", "最高"], required=False)
    code_col = _find_column(result, ["ts_code", "code", "symbol", "证券代码"], required=False)

    result[date_col] = pd.to_datetime(result[date_col], errors="coerce")
    numeric_columns = [close_col, volume_col]
    for column in (open_col, high_col):
        if column is not None:
            numeric_columns.append(column)
    for column in numeric_columns:
        result[column] = pd.to_numeric(result[column], errors="coerce")

    sort_columns = ([code_col] if code_col else []) + [date_col]
    result = result.sort_values(sort_columns, kind="mergesort").copy()

    if code_col:
        grouped = result.groupby(code_col, sort=False, group_keys=False)

        def shift(series, periods=1):
            return series.groupby(result[code_col], sort=False).shift(periods)

        def rolling(series, window, min_periods, operation):
            groups = series.groupby(result[code_col], sort=False)
            rolled = groups.rolling(window, min_periods=min_periods)
            values = getattr(rolled, operation)().reset_index(level=0, drop=True)
            return values.reindex(result.index)
    else:
        grouped = None

        def shift(series, periods=1):
            return series.shift(periods)

        def rolling(series, window, min_periods, operation):
            return getattr(series.rolling(window, min_periods=min_periods), operation)()

    close = result[close_col]
    volume = result[volume_col]
    previous_close = shift(close)
    daily_return = close.div(previous_close).sub(1.0)

    baseline_volume = rolling(shift(volume), 20, 10, "median")
    volume_ratio = volume.div(baseline_volume.where(baseline_volume > 0))

    close_five_days_ago = shift(close, 5)
    five_day_return = close.div(close_five_days_ago).sub(1.0)
    prior_20_day_low = rolling(shift(close), 20, 10, "min")
    advance_from_low = close.div(prior_20_day_low.where(prior_20_day_low > 0)).sub(1.0)

    prior_20_day_high = rolling(shift(close), 20, 10, "max")
    near_recent_high = close >= prior_20_day_high.mul(0.97)

    if open_col is not None:
        positive_session = close >= result[open_col]
    else:
        positive_session = daily_return > 0

    if high_col is not None:
        valid_high = result[high_col].where(result[high_col] > 0)
        closes_firm = close.div(valid_high) >= 0.97
    else:
        closes_firm = daily_return >= 0.01

    signal = (
        volume_ratio.between(2.0, 6.0, inclusive="both")
        & daily_return.between(0.01, 0.05, inclusive="both")
        & five_day_return.le(0.08)
        & advance_from_low.le(0.15)
        & near_recent_high
        & positive_session
        & closes_firm
        & close.gt(0)
        & volume.gt(0)
    )

    result["volume_ratio_20d"] = volume_ratio
    result["daily_return"] = daily_return
    result["five_day_return"] = five_day_return
    result["advance_from_20d_low"] = advance_from_low
    result["signal"] = signal.fillna(False).astype(bool)
    return result
