import pandas as pd


STRATEGY_META = {
    "name": "short_term_oversold_reversal",
    "market": "A_share",
    "frequency": "daily",
    "description": "连续下跌并出现收盘止跌信号后买入，价格恢复至5日均线附近时卖出。",
    "required_columns": ["trade_date", "close"],
    "signal_column": "signal",
    "position_column": "position",
    "parameters": {
        "decline_days": 3,
        "minimum_decline": 0.05,
        "moving_average_window": 5,
        "exit_distance": 0.005,
    },
}


def trade_function(df):
    """Generate close-of-day trading signals without using future data.

    signal: 1 means buy, -1 means sell, and 0 means hold/no action.
    position: 1 means the strategy holds a position after the day's signal.
    """
    required = {"trade_date", "close"}
    missing = required.difference(df.columns)
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(sorted(missing)))

    result = df.copy()
    result = result.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    result["close"] = pd.to_numeric(result["close"], errors="coerce")

    close = result["close"]
    daily_return = close.pct_change(fill_method=None)
    moving_average = close.rolling(5, min_periods=5).mean()

    prior_declines = (
        daily_return.shift(1).lt(0)
        & daily_return.shift(2).lt(0)
        & daily_return.shift(3).lt(0)
    )
    prior_total_decline = close.shift(1).div(close.shift(4)).sub(1.0)
    stopped_falling = close.gt(close.shift(1))

    entry_condition = (
        prior_declines
        & prior_total_decline.le(-0.05)
        & stopped_falling
        & close.notna()
    ).fillna(False)

    recovery_condition = (
        close.ge(moving_average.mul(0.995))
        & close.notna()
        & moving_average.notna()
    ).fillna(False)

    signals = []
    positions = []
    holding = False

    for entry, recovery in zip(entry_condition, recovery_condition):
        signal = 0
        if not holding and bool(entry):
            signal = 1
            holding = True
        elif holding and bool(recovery):
            signal = -1
            holding = False

        signals.append(signal)
        positions.append(1 if holding else 0)

    result["ma_5"] = moving_average
    result["signal"] = pd.Series(signals, index=result.index, dtype="int8")
    result["position"] = pd.Series(positions, index=result.index, dtype="int8")
    return result
