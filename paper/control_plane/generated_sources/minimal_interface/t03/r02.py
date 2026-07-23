import pandas as pd


STRATEGY_META = {
    "name": "short_term_oversold_reversal",
    "market": "A-share",
    "frequency": "daily",
    "description": "Buy after three consecutive down closes when price stabilizes, and sell when price recovers to the vicinity of its 5-day moving average.",
    "required_columns": ["trade_date", "close"],
    "parameters": {
        "decline_days": 3,
        "oversold_lookback": 5,
        "minimum_drawdown": 0.05,
        "moving_average_window": 5,
        "moving_average_tolerance": 0.005
    },
    "signal_values": {"buy": 1, "hold": 0, "sell": -1}
}


def trade_function(df):
    """Return a date-sorted dataframe containing causal daily trading signals."""
    required = {"trade_date", "close"}
    missing = required.difference(df.columns)
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(sorted(missing)))

    result = df.copy()
    result["_input_order"] = range(len(result))
    result["trade_date"] = pd.to_datetime(result["trade_date"], errors="coerce")
    result["close"] = pd.to_numeric(result["close"], errors="coerce")
    result = result.sort_values(
        ["trade_date", "_input_order"], kind="mergesort"
    ).reset_index(drop=True)

    close = result["close"]
    daily_change = close.pct_change(fill_method=None)
    prior_three_down = (
        daily_change.shift(1).lt(0)
        & daily_change.shift(2).lt(0)
        & daily_change.shift(3).lt(0)
    )
    prior_five_day_high = close.shift(1).rolling(5, min_periods=5).max()
    prior_drawdown = close.shift(1).div(prior_five_day_high).sub(1.0)

    stabilized = daily_change.ge(0) & close.ge(close.shift(1))
    oversold = prior_drawdown.le(-0.05)
    entry_condition = prior_three_down & oversold & stabilized

    short_ma = close.rolling(5, min_periods=5).mean()
    recovered_to_ma = close.ge(short_ma.mul(0.995))

    signal = pd.Series(0, index=result.index, dtype="int8")
    position = pd.Series(0, index=result.index, dtype="int8")
    holding = False

    for i in range(len(result)):
        if not holding and bool(entry_condition.iloc[i]):
            signal.iloc[i] = 1
            holding = True
        elif holding and bool(recovered_to_ma.iloc[i]):
            signal.iloc[i] = -1
            holding = False
        position.iloc[i] = int(holding)

    result["short_ma"] = short_ma
    result["buy_signal"] = signal.eq(1)
    result["sell_signal"] = signal.eq(-1)
    result["signal"] = signal
    result["position"] = position
    return result.drop(columns=["_input_order"])
