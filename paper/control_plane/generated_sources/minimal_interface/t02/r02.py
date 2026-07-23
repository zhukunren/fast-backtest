import pandas as pd


STRATEGY_META = {
    "name": "price_volume_breakout_20d",
    "description": "买入收盘价突破此前20个交易日价格区间上沿且成交量明显放大的股票，收盘价跌回突破位时退出。",
    "frequency": "daily",
    "lookback_days": 20,
    "parameters": {
        "volume_multiplier": 1.5
    },
    "required_columns": ["trade_date", "close", "volume"],
    "signal_convention": {
        "1": "buy",
        "0": "hold",
        "-1": "sell"
    }
}


def trade_function(df):
    """Generate causal daily breakout signals and positions from an A-share panel."""
    required = {"trade_date", "close", "volume"}
    missing = sorted(required.difference(df.columns), key=str.casefold)
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(missing))

    result = df.copy()
    result["_original_order"] = range(len(result))

    symbol_column = next(
        (name for name in ("ts_code", "symbol", "stock_code", "code") if name in result.columns),
        None,
    )
    group_columns = [symbol_column] if symbol_column else []
    sort_columns = group_columns + ["trade_date"]
    result = result.sort_values(sort_columns, kind="mergesort").reset_index(drop=True)

    result["breakout_upper"] = pd.NA
    result["volume_average_20d"] = pd.NA
    result["breakout"] = False
    result["signal"] = 0
    result["position"] = 0
    result["active_breakout_level"] = pd.NA

    if symbol_column:
        groups = result.groupby(symbol_column, sort=False, dropna=False).groups.values()
    else:
        groups = [result.index]

    for group_index in groups:
        idx = list(group_index)
        close = pd.to_numeric(result.loc[idx, "close"], errors="coerce")
        volume = pd.to_numeric(result.loc[idx, "volume"], errors="coerce")

        prior_upper = close.shift(1).rolling(20, min_periods=20).max()
        prior_volume_average = volume.shift(1).rolling(20, min_periods=20).mean()
        breakout = (
            close.gt(prior_upper)
            & volume.gt(prior_volume_average * STRATEGY_META["parameters"]["volume_multiplier"])
            & close.notna()
            & volume.notna()
        )

        signals = []
        positions = []
        active_levels = []
        in_position = False
        active_level = None

        for current_close, is_breakout, breakout_level in zip(
            close.tolist(), breakout.tolist(), prior_upper.tolist()
        ):
            signal = 0
            if not in_position and bool(is_breakout):
                in_position = True
                active_level = float(breakout_level)
                signal = 1
            elif in_position and (
                pd.isna(current_close) or current_close <= active_level
            ):
                in_position = False
                active_level = None
                signal = -1

            signals.append(signal)
            positions.append(int(in_position))
            active_levels.append(active_level)

        result.loc[idx, "breakout_upper"] = prior_upper.to_numpy()
        result.loc[idx, "volume_average_20d"] = prior_volume_average.to_numpy()
        result.loc[idx, "breakout"] = breakout.to_numpy()
        result.loc[idx, "signal"] = signals
        result.loc[idx, "position"] = positions
        result.loc[idx, "active_breakout_level"] = active_levels

    result = result.sort_values("_original_order", kind="mergesort")
    return result.drop(columns="_original_order").reset_index(drop=True)
