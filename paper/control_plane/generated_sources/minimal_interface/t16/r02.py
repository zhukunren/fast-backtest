"""A-share daily narrow-range breakout research strategy."""

import pandas as pd


STRATEGY_META = {
    "name": "narrow_range_close_breakout",
    "frequency": "daily",
    "market": "A-share",
    "description": "Detect a close-confirmed upside breakout from a narrow trading range and exit failed breakouts.",
    "required_columns": ["trade_date", "high", "low", "close"],
    "parameters": {
        "range_window": 20,
        "max_range_width": 0.08,
        "breakout_buffer": 0.002,
        "failure_buffer": 0.005,
        "failure_window": 5,
    },
    "lookahead_safe": True,
}


def trade_function(df):
    """Return the input data with breakout, exit, and position columns added."""
    required = {"trade_date", "high", "low", "close"}
    missing = sorted(required.difference(df.columns), key=str.casefold)
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(missing))

    result = df.copy()
    result["_original_order"] = range(len(result))

    symbol_candidates = ("symbol", "ts_code", "stock_code", "code")
    symbol_col = next((name for name in symbol_candidates if name in result.columns), None)
    group_cols = [symbol_col] if symbol_col else []
    sort_cols = group_cols + ["trade_date", "_original_order"]
    result = result.sort_values(sort_cols, kind="mergesort").reset_index(drop=True)

    window = int(STRATEGY_META["parameters"]["range_window"])
    max_width = float(STRATEGY_META["parameters"]["max_range_width"])
    breakout_buffer = float(STRATEGY_META["parameters"]["breakout_buffer"])
    failure_buffer = float(STRATEGY_META["parameters"]["failure_buffer"])
    failure_window = int(STRATEGY_META["parameters"]["failure_window"])

    result["range_upper"] = pd.NA
    result["range_lower"] = pd.NA
    result["range_width"] = pd.NA
    result["is_narrow_range"] = False
    result["entry_signal"] = 0
    result["exit_signal"] = 0
    result["position"] = 0
    result["breakout_level"] = pd.NA

    groups = result.groupby(group_cols, sort=False, dropna=False) if group_cols else [(None, result)]

    for _, group in groups:
        idx = group.index
        high = pd.to_numeric(group["high"], errors="coerce")
        low = pd.to_numeric(group["low"], errors="coerce")
        close = pd.to_numeric(group["close"], errors="coerce")

        # Shift before rolling so today's bar cannot define its own breakout range.
        upper = high.shift(1).rolling(window, min_periods=window).max()
        lower = low.shift(1).rolling(window, min_periods=window).min()
        width = upper.div(lower.where(lower > 0)).sub(1.0)
        narrow = width.le(max_width).fillna(False)
        breakout = narrow & close.gt(upper.mul(1.0 + breakout_buffer))

        result.loc[idx, "range_upper"] = upper.to_numpy()
        result.loc[idx, "range_lower"] = lower.to_numpy()
        result.loc[idx, "range_width"] = width.to_numpy()
        result.loc[idx, "is_narrow_range"] = narrow.to_numpy()

        in_position = False
        active_level = None
        bars_since_entry = 0

        for row_index, is_breakout, current_close, current_upper in zip(
            idx, breakout, close, upper
        ):
            entry = 0
            exit_ = 0

            if not in_position:
                if bool(is_breakout) and pd.notna(current_close) and pd.notna(current_upper):
                    in_position = True
                    active_level = float(current_upper)
                    bars_since_entry = 0
                    entry = 1
            else:
                bars_since_entry += 1
                failed = (
                    bars_since_entry <= failure_window
                    and pd.notna(current_close)
                    and float(current_close) < active_level * (1.0 - failure_buffer)
                )
                if failed:
                    exit_ = 1
                    in_position = False
                    active_level = None
                    bars_since_entry = 0

            result.at[row_index, "entry_signal"] = entry
            result.at[row_index, "exit_signal"] = exit_
            result.at[row_index, "position"] = int(in_position)
            if active_level is not None:
                result.at[row_index, "breakout_level"] = active_level

    result["signal"] = result["entry_signal"] - result["exit_signal"]
    result = result.sort_values("_original_order", kind="mergesort")
    return result.drop(columns=["_original_order"]).reset_index(drop=True)
