import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "narrow_range_close_breakout",
    "market": "A-share",
    "frequency": "daily",
    "description": "识别窄幅横盘后的收盘确认向上突破，并在突破失败时退出。",
    "required_columns": ["trade_date", "high", "low", "close"],
    "parameters": {
        "range_window": 20,
        "max_range_width": 0.08,
        "max_atr_ratio": 0.025,
        "breakout_buffer": 0.002,
        "failure_window": 5,
        "failure_buffer": 0.005,
        "max_holding_days": 40,
    },
    "signal_columns": [
        "entry_signal",
        "exit_signal",
        "target_position",
        "breakout_level",
        "failed_breakout",
    ],
}


def trade_function(df):
    required = {"trade_date", "high", "low", "close"}
    missing = sorted(required.difference(df.columns), key=str.casefold)
    if missing:
        raise ValueError("missing required columns: " + ", ".join(missing))

    result = df.copy()
    result["_original_order"] = np.arange(len(result))
    result = result.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    high = pd.to_numeric(result["high"], errors="coerce")
    low = pd.to_numeric(result["low"], errors="coerce")
    close = pd.to_numeric(result["close"], errors="coerce")

    range_window = int(STRATEGY_META["parameters"]["range_window"])
    max_range_width = float(STRATEGY_META["parameters"]["max_range_width"])
    max_atr_ratio = float(STRATEGY_META["parameters"]["max_atr_ratio"])
    breakout_buffer = float(STRATEGY_META["parameters"]["breakout_buffer"])
    failure_window = int(STRATEGY_META["parameters"]["failure_window"])
    failure_buffer = float(STRATEGY_META["parameters"]["failure_buffer"])
    max_holding_days = int(STRATEGY_META["parameters"]["max_holding_days"])

    previous_close = close.shift(1)
    true_range = pd.concat(
        [
            high - low,
            (high - previous_close).abs(),
            (low - previous_close).abs(),
        ],
        axis=1,
    ).max(axis=1)

    prior_resistance = high.shift(1).rolling(range_window, min_periods=range_window).max()
    prior_support = low.shift(1).rolling(range_window, min_periods=range_window).min()
    prior_mean_close = close.shift(1).rolling(range_window, min_periods=range_window).mean()
    prior_atr = true_range.shift(1).rolling(range_window, min_periods=range_window).mean()

    range_width = (prior_resistance - prior_support) / prior_mean_close.replace(0, np.nan)
    atr_ratio = prior_atr / prior_mean_close.replace(0, np.nan)
    narrow_range = (range_width <= max_range_width) & (atr_ratio <= max_atr_ratio)

    close_confirmed_breakout = (
        narrow_range
        & (close > prior_resistance * (1.0 + breakout_buffer))
        & (previous_close <= prior_resistance)
    )

    entry_signal = np.zeros(len(result), dtype=np.int8)
    exit_signal = np.zeros(len(result), dtype=np.int8)
    target_position = np.zeros(len(result), dtype=np.int8)
    failed_breakout = np.zeros(len(result), dtype=np.int8)
    active_breakout_level = np.full(len(result), np.nan, dtype=float)

    in_position = False
    breakout_level = np.nan
    entry_index = -1

    for i in range(len(result)):
        current_close = close.iat[i]

        if not in_position:
            if bool(close_confirmed_breakout.iat[i]) and np.isfinite(current_close):
                in_position = True
                breakout_level = float(prior_resistance.iat[i])
                entry_index = i
                entry_signal[i] = 1
                target_position[i] = 1
                active_breakout_level[i] = breakout_level
            continue

        holding_days = i - entry_index
        active_breakout_level[i] = breakout_level
        failure_threshold = breakout_level * (1.0 - failure_buffer)
        is_failed_breakout = (
            holding_days <= failure_window
            and np.isfinite(current_close)
            and current_close < failure_threshold
        )
        is_time_exit = holding_days >= max_holding_days

        if is_failed_breakout or is_time_exit:
            exit_signal[i] = 1
            failed_breakout[i] = int(is_failed_breakout)
            target_position[i] = 0
            in_position = False
            breakout_level = np.nan
            entry_index = -1
        else:
            target_position[i] = 1

    result["range_resistance"] = prior_resistance
    result["range_support"] = prior_support
    result["range_width"] = range_width
    result["atr_ratio"] = atr_ratio
    result["narrow_range"] = narrow_range.fillna(False).astype(np.int8)
    result["close_confirmed_breakout"] = close_confirmed_breakout.fillna(False).astype(np.int8)
    result["entry_signal"] = entry_signal
    result["exit_signal"] = exit_signal
    result["target_position"] = target_position
    result["breakout_level"] = active_breakout_level
    result["failed_breakout"] = failed_breakout

    result = result.sort_values("_original_order", kind="mergesort")
    return result.drop(columns=["_original_order"]).reset_index(drop=True)
