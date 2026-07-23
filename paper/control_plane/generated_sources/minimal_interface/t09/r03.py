import pandas as pd


STRATEGY_META = {
    "name": "volatility_contraction_upside_breakout",
    "market": "A-share",
    "frequency": "daily",
    "description": "识别波动率收缩后的向上突破，并要求突破日成交量高于近期均值。",
    "required_columns": ["trade_date", "high", "close", "volume"],
    "signal_type": "boolean_entry",
    "parameters": {
        "breakout_window": 20,
        "volume_window": 20,
        "volatility_window": 10,
        "contraction_lookback": 60,
        "contraction_quantile": 0.30,
        "contraction_days": 3,
        "volume_multiplier": 1.20,
    },
}


def trade_function(df):
    """Return a boolean entry signal aligned to the input dataframe index."""
    required = set(STRATEGY_META["required_columns"])
    missing = sorted(required.difference(df.columns), key=str.casefold)
    if missing:
        raise ValueError(f"Missing required columns: {missing}")

    if df.empty:
        return pd.Series(False, index=df.index, name="signal", dtype=bool)

    data = df.loc[:, ["trade_date", "high", "close", "volume"]].copy()
    data["_input_position"] = range(len(data))
    data = data.sort_values(
        ["trade_date", "_input_position"], kind="mergesort"
    ).reset_index(drop=True)

    high = pd.to_numeric(data["high"], errors="coerce")
    close = pd.to_numeric(data["close"], errors="coerce")
    volume = pd.to_numeric(data["volume"], errors="coerce")

    breakout_window = STRATEGY_META["parameters"]["breakout_window"]
    volume_window = STRATEGY_META["parameters"]["volume_window"]
    volatility_window = STRATEGY_META["parameters"]["volatility_window"]
    contraction_lookback = STRATEGY_META["parameters"]["contraction_lookback"]
    contraction_quantile = STRATEGY_META["parameters"]["contraction_quantile"]
    contraction_days = STRATEGY_META["parameters"]["contraction_days"]
    volume_multiplier = STRATEGY_META["parameters"]["volume_multiplier"]

    prior_breakout_level = high.shift(1).rolling(
        breakout_window, min_periods=breakout_window
    ).max()
    prior_average_volume = volume.shift(1).rolling(
        volume_window, min_periods=volume_window
    ).mean()

    daily_return = close.pct_change(fill_method=None)
    realized_volatility = daily_return.rolling(
        volatility_window, min_periods=volatility_window
    ).std()
    contraction_threshold = realized_volatility.shift(1).rolling(
        contraction_lookback, min_periods=contraction_lookback
    ).quantile(contraction_quantile)
    contracted = realized_volatility < contraction_threshold
    recent_contraction = contracted.shift(1).rolling(
        contraction_days, min_periods=contraction_days
    ).sum().eq(contraction_days)

    price_breakout = (close > prior_breakout_level) & (close > close.shift(1))
    volume_confirmation = volume > prior_average_volume * volume_multiplier
    valid_market_data = (close > 0) & (high > 0) & (volume > 0)

    signal = (
        recent_contraction
        & price_breakout
        & volume_confirmation
        & valid_market_data
    ).fillna(False)

    result = pd.Series(False, index=range(len(data)), dtype=bool)
    result.iloc[data["_input_position"].to_numpy()] = signal.to_numpy(dtype=bool)
    result.index = df.index
    result.name = "signal"
    return result
