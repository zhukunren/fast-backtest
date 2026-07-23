import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "narrow_range_close_breakout",
    "market": "A-share",
    "frequency": "daily",
    "description": "识别窄幅横盘区间的收盘确认向上突破，并在突破后快速跌回区间时退出。",
    "parameters": {
        "range_window": 20,
        "max_range_width": 0.08,
        "breakout_buffer": 0.003,
        "failure_window": 5,
    },
    "signal_definition": {
        "signal": "1=买入，-1=退出，0=无操作",
        "position": "1=持有，0=空仓",
    },
}


def trade_function(df):
    required_columns = {"trade_date", "high", "low", "close"}
    missing_columns = required_columns.difference(df.columns)
    if missing_columns:
        raise ValueError(
            "Missing required columns: " + ", ".join(sorted(missing_columns))
        )

    result = df.copy()
    result["_original_order"] = np.arange(len(result))
    result = result.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    close = pd.to_numeric(result["close"], errors="coerce")
    high = pd.to_numeric(result["high"], errors="coerce")
    low = pd.to_numeric(result["low"], errors="coerce")

    range_window = STRATEGY_META["parameters"]["range_window"]
    max_range_width = STRATEGY_META["parameters"]["max_range_width"]
    breakout_buffer = STRATEGY_META["parameters"]["breakout_buffer"]
    failure_window = STRATEGY_META["parameters"]["failure_window"]

    prior_range_high = high.shift(1).rolling(
        range_window, min_periods=range_window
    ).max()
    prior_range_low = low.shift(1).rolling(
        range_window, min_periods=range_window
    ).min()
    range_width = (prior_range_high - prior_range_low) / prior_range_low.replace(0, np.nan)

    narrow_range = range_width.le(max_range_width)
    close_confirmed_breakout = (
        narrow_range
        & close.gt(prior_range_high * (1.0 + breakout_buffer))
        & close.shift(1).le(prior_range_high)
    )

    signal = np.zeros(len(result), dtype=np.int8)
    position = np.zeros(len(result), dtype=np.int8)
    active_breakout_level = np.full(len(result), np.nan)
    failed_breakout = np.zeros(len(result), dtype=bool)

    in_position = False
    breakout_level = np.nan
    breakout_index = -1

    for i in range(len(result)):
        current_close = close.iat[i]

        if not in_position:
            if bool(close_confirmed_breakout.iat[i]) and pd.notna(current_close):
                in_position = True
                breakout_level = float(prior_range_high.iat[i])
                breakout_index = i
                signal[i] = 1
        else:
            bars_since_breakout = i - breakout_index
            is_failed_breakout = (
                1 <= bars_since_breakout <= failure_window
                and pd.notna(current_close)
                and current_close < breakout_level
            )

            if is_failed_breakout:
                signal[i] = -1
                failed_breakout[i] = True
                in_position = False
                breakout_level = np.nan
                breakout_index = -1

        position[i] = 1 if in_position else 0
        if in_position:
            active_breakout_level[i] = breakout_level

    result["range_high"] = prior_range_high
    result["range_low"] = prior_range_low
    result["range_width"] = range_width
    result["narrow_range"] = narrow_range.fillna(False)
    result["breakout_confirmed"] = close_confirmed_breakout.fillna(False)
    result["failed_breakout"] = failed_breakout
    result["breakout_level"] = active_breakout_level
    result["signal"] = signal
    result["position"] = position

    result = result.sort_values("_original_order", kind="mergesort")
    return result.drop(columns=["_original_order"]).reset_index(drop=True)
