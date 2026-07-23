import pandas as pd


STRATEGY_META = {
    "name": "near_high_pullback_restrengthening",
    "market": "A-share",
    "frequency": "daily",
    "description": "选择接近阶段新高、刚完成温和回调并重新走强的股票。",
    "required_columns": ["trade_date", "close", "high", "low", "volume"],
    "signal_column": "signal",
    "signal_values": {"buy": 1, "hold": 0, "sell": -1},
    "parameters": {
        "stage_window": 60,
        "pullback_window": 8,
        "trend_window": 20,
        "volume_window": 20,
        "near_high_ratio": 0.95,
        "min_pullback": 0.03,
        "max_pullback": 0.10,
        "stop_loss": 0.07,
        "max_holding_days": 20,
    },
}


def _calculate_one_stock(group):
    group = group.sort_values(["trade_date", "_input_order"], kind="mergesort").copy()

    close = pd.to_numeric(group["close"], errors="coerce")
    high = pd.to_numeric(group["high"], errors="coerce")
    low = pd.to_numeric(group["low"], errors="coerce")
    volume = pd.to_numeric(group["volume"], errors="coerce")

    prior_stage_high = high.shift(1).rolling(60, min_periods=40).max()
    close_ma20 = close.shift(1).rolling(20, min_periods=15).mean()
    volume_ma20 = volume.shift(1).rolling(20, min_periods=15).mean()

    drawdown = close.div(prior_stage_high).sub(1.0)
    recent_deepest_drawdown = drawdown.shift(1).rolling(8, min_periods=4).min()
    recent_low = low.shift(1).rolling(8, min_periods=4).min()
    prior_close = close.shift(1)
    prior_high = high.shift(1)

    near_stage_high = close >= prior_stage_high * 0.95
    moderate_pullback = recent_deepest_drawdown.between(-0.10, -0.03)
    pullback_holds_trend = recent_low >= close_ma20 * 0.95
    renewed_strength = (close > prior_high) & (close > prior_close)
    positive_candle = close > group["open"] if "open" in group.columns else close > prior_close
    volume_confirmation = volume.between(volume_ma20 * 0.80, volume_ma20 * 2.50)

    entry = (
        near_stage_high
        & moderate_pullback
        & pullback_holds_trend
        & renewed_strength
        & positive_candle
        & volume_confirmation
    ).fillna(False)

    signal = pd.Series(0, index=group.index, dtype="int8")
    position = pd.Series(0, index=group.index, dtype="int8")
    entry_price = None
    holding_days = 0

    for index in group.index:
        current_close = close.loc[index]
        current_ma20 = close_ma20.loc[index]

        if entry_price is None:
            if bool(entry.loc[index]) and pd.notna(current_close):
                signal.loc[index] = 1
                position.loc[index] = 1
                entry_price = float(current_close)
                holding_days = 0
        else:
            holding_days += 1
            stop_triggered = pd.notna(current_close) and current_close <= entry_price * 0.93
            trend_failed = (
                pd.notna(current_close)
                and pd.notna(current_ma20)
                and current_close < current_ma20
            )
            time_exit = holding_days >= 20

            if stop_triggered or trend_failed or time_exit:
                signal.loc[index] = -1
                position.loc[index] = 0
                entry_price = None
                holding_days = 0
            else:
                position.loc[index] = 1

    group["signal"] = signal
    group["target_position"] = position
    return group


def trade_function(df):
    required = {"trade_date", "close", "high", "low", "volume"}
    missing = sorted(required.difference(df.columns), key=str.casefold)
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(missing))

    result = df.copy()
    result["_input_order"] = range(len(result))

    symbol_columns = [
        column
        for column in ("stock_code", "ts_code", "code", "symbol")
        if column in result.columns
    ]

    if symbol_columns:
        symbol_column = symbol_columns[0]
        pieces = []
        for _, group in result.groupby(symbol_column, sort=True, dropna=False):
            pieces.append(_calculate_one_stock(group))
        result = pd.concat(pieces, axis=0) if pieces else result
    else:
        result = _calculate_one_stock(result)

    result = result.sort_values("_input_order", kind="mergesort")
    return result.drop(columns=["_input_order"])
