import pandas as pd


STRATEGY_META = {
    "name": "gap_down_fast_reclaim",
    "market": "A-share",
    "frequency": "daily",
    "description": "Track a downward opening gap, enter after the close quickly reclaims the pre-gap close, and exit when the close falls below that level again.",
    "parameters": {
        "gap_threshold": 0.01,
        "max_reclaim_days": 5,
    },
    "required_columns": ["trade_date", "open", "close"],
    "output_columns": [
        "gap_down",
        "reclaim_level",
        "reclaim_confirmed",
        "entry_signal",
        "exit_signal",
        "position",
    ],
    "signal_timing": "Signals are confirmed using the current daily close and are intended for execution from the next tradable bar.",
}


def trade_function(df):
    required = {"trade_date", "open", "close"}
    missing = required.difference(df.columns)
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(sorted(missing)))

    result = df.copy()
    result["_original_order"] = range(len(result))
    result = result.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    open_price = pd.to_numeric(result["open"], errors="coerce")
    close_price = pd.to_numeric(result["close"], errors="coerce")
    previous_close = close_price.shift(1)

    gap_threshold = float(STRATEGY_META["parameters"]["gap_threshold"])
    max_reclaim_days = int(STRATEGY_META["parameters"]["max_reclaim_days"])

    gap_down = (
        open_price.notna()
        & previous_close.notna()
        & (open_price <= previous_close * (1.0 - gap_threshold))
    )

    n = len(result)
    reclaim_level = [float("nan")] * n
    reclaim_confirmed = [False] * n
    entry_signal = [False] * n
    exit_signal = [False] * n
    position = [0] * n

    active_gap_level = None
    active_gap_age = 0
    held_level = None
    in_position = False

    for i in range(n):
        current_close = close_price.iloc[i]

        if in_position:
            reclaim_level[i] = held_level
            if pd.notna(current_close) and current_close < held_level:
                exit_signal[i] = True
                in_position = False
                held_level = None
                position[i] = 0
            else:
                position[i] = 1
            continue

        if bool(gap_down.iloc[i]):
            active_gap_level = float(previous_close.iloc[i])
            active_gap_age = 0

        if active_gap_level is None:
            position[i] = 0
            continue

        reclaim_level[i] = active_gap_level
        active_gap_age += 1

        if pd.notna(current_close) and current_close >= active_gap_level:
            reclaim_confirmed[i] = True
            entry_signal[i] = True
            in_position = True
            held_level = active_gap_level
            position[i] = 1
            active_gap_level = None
            active_gap_age = 0
        elif active_gap_age >= max_reclaim_days:
            active_gap_level = None
            active_gap_age = 0

    result["gap_down"] = gap_down.astype(bool)
    result["reclaim_level"] = reclaim_level
    result["reclaim_confirmed"] = reclaim_confirmed
    result["entry_signal"] = entry_signal
    result["exit_signal"] = exit_signal
    result["position"] = position

    result = result.sort_values("_original_order", kind="mergesort")
    result = result.drop(columns=["_original_order"]).reset_index(drop=True)
    return result
