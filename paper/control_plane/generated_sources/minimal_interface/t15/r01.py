import pandas as pd


STRATEGY_META = {
    "name": "ema_price_position_confirm",
    "market": "A-share",
    "frequency": "daily",
    "description": "指数平滑均线交叉与价格区间位置双重确认，并要求连续交易日成立以过滤单日噪声。",
    "parameters": {
        "fast_span": 12,
        "slow_span": 26,
        "position_window": 20,
        "entry_position": 0.60,
        "exit_position": 0.40,
        "confirm_days": 2,
    },
    "required_columns": ["trade_date", "close"],
    "signal_column": "signal",
    "position_column": "target_position",
}


def trade_function(df):
    required = {"trade_date", "close"}
    missing = sorted(required.difference(df.columns), key=str.casefold)
    if missing:
        raise ValueError("missing required columns: " + ", ".join(missing))

    result = df.copy()
    result["_original_order"] = range(len(result))
    result = result.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    close = pd.to_numeric(result["close"], errors="coerce")
    fast_span = STRATEGY_META["parameters"]["fast_span"]
    slow_span = STRATEGY_META["parameters"]["slow_span"]
    position_window = STRATEGY_META["parameters"]["position_window"]
    confirm_days = STRATEGY_META["parameters"]["confirm_days"]

    result["ema_fast"] = close.ewm(
        span=fast_span, adjust=False, min_periods=fast_span
    ).mean()
    result["ema_slow"] = close.ewm(
        span=slow_span, adjust=False, min_periods=slow_span
    ).mean()

    rolling_low = close.rolling(position_window, min_periods=position_window).min()
    rolling_high = close.rolling(position_window, min_periods=position_window).max()
    price_range = (rolling_high - rolling_low).where(rolling_high > rolling_low)
    result["price_position"] = ((close - rolling_low) / price_range).clip(0.0, 1.0)

    bullish = (
        (result["ema_fast"] > result["ema_slow"])
        & (close > result["ema_fast"])
        & (result["price_position"] >= STRATEGY_META["parameters"]["entry_position"])
    ).fillna(False)
    bearish = (
        (result["ema_fast"] < result["ema_slow"])
        & (close < result["ema_fast"])
        & (result["price_position"] <= STRATEGY_META["parameters"]["exit_position"])
    ).fillna(False)

    entry_confirmed = (
        bullish.astype("int8").rolling(confirm_days, min_periods=confirm_days).sum()
        == confirm_days
    )
    exit_confirmed = (
        bearish.astype("int8").rolling(confirm_days, min_periods=confirm_days).sum()
        == confirm_days
    )

    signals = []
    positions = []
    position = 0
    for enter, exit_ in zip(entry_confirmed, exit_confirmed):
        signal = 0
        if position == 0 and bool(enter):
            position = 1
            signal = 1
        elif position == 1 and bool(exit_):
            position = 0
            signal = -1
        signals.append(signal)
        positions.append(position)

    result["signal"] = pd.Series(signals, index=result.index, dtype="int8")
    result["target_position"] = pd.Series(positions, index=result.index, dtype="int8")

    result = result.sort_values("_original_order", kind="mergesort")
    return result.drop(columns=["_original_order"]).reset_index(drop=True)
