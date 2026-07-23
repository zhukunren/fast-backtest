import pandas as pd


STRATEGY_META = {
    "name": "20日放量突破回落退出",
    "market": "A-share",
    "frequency": "daily",
    "description": "收盘价突破此前20个交易日最高价且成交量显著放大时买入；持仓后收盘价跌回入场突破位时退出。",
    "required_columns": ["trade_date", "close", "volume"],
    "optional_symbol_columns": ["symbol", "stock_code", "ts_code", "code"],
    "parameters": {
        "lookback": 20,
        "volume_lookback": 20,
        "volume_multiplier": 1.5
    },
    "signal_columns": ["buy_signal", "sell_signal", "position", "breakout_level"],
    "lookahead_bias": False
}


def trade_function(df):
    """Generate daily breakout entry and failed-breakout exit signals."""
    required = {"trade_date", "close", "volume"}
    missing = required.difference(df.columns)
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(sorted(missing)))

    result = df.copy()
    result["_original_order"] = range(len(result))
    result["trade_date"] = pd.to_datetime(result["trade_date"])

    symbol_column = next(
        (column for column in ("symbol", "stock_code", "ts_code", "code") if column in result.columns),
        None
    )
    group_columns = [symbol_column] if symbol_column else []
    sort_columns = group_columns + ["trade_date", "_original_order"]
    result = result.sort_values(sort_columns, kind="mergesort").reset_index(drop=True)

    def calculate_signals(group):
        group = group.copy()
        close = pd.to_numeric(group["close"], errors="coerce")
        volume = pd.to_numeric(group["volume"], errors="coerce")

        prior_high = close.shift(1).rolling(window=20, min_periods=20).max()
        prior_volume_mean = volume.shift(1).rolling(window=20, min_periods=20).mean()
        breakout = (
            close.gt(prior_high)
            & volume.gt(prior_volume_mean * 1.5)
            & close.notna()
            & volume.notna()
        )

        buy_signal = pd.Series(False, index=group.index, dtype=bool)
        sell_signal = pd.Series(False, index=group.index, dtype=bool)
        position = pd.Series(0, index=group.index, dtype="int8")
        breakout_level = pd.Series(float("nan"), index=group.index, dtype=float)

        in_position = False
        active_breakout_level = None

        for index in group.index:
            current_close = close.loc[index]

            if not in_position and bool(breakout.loc[index]):
                in_position = True
                active_breakout_level = float(prior_high.loc[index])
                buy_signal.loc[index] = True
            elif (
                in_position
                and pd.notna(current_close)
                and current_close <= active_breakout_level
            ):
                sell_signal.loc[index] = True
                in_position = False
                active_breakout_level = None

            position.loc[index] = int(in_position)
            if active_breakout_level is not None:
                breakout_level.loc[index] = active_breakout_level

        group["prior_20d_high"] = prior_high
        group["prior_20d_volume_mean"] = prior_volume_mean
        group["volume_ratio"] = volume.div(prior_volume_mean.where(prior_volume_mean.ne(0)))
        group["buy_signal"] = buy_signal
        group["sell_signal"] = sell_signal
        group["position"] = position
        group["breakout_level"] = breakout_level
        return group

    if symbol_column:
        result = result.groupby(symbol_column, group_keys=False, sort=False).apply(calculate_signals)
        result = result.reset_index(drop=True)
    else:
        result = calculate_signals(result)

    result = result.sort_values("_original_order", kind="mergesort")
    return result.drop(columns=["_original_order"]).reset_index(drop=True)
