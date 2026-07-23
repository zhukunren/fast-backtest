import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "gap_down_fast_reclaim",
    "version": "1.0.0",
    "frequency": "daily",
    "market": "A-share",
    "description": "向下跳空后，以当日收盘重新站上前收盘价作为收复确认；确认后持有，再次收盘跌破该次收复基准时退出。",
    "required_columns": ["trade_date", "open", "close"],
    "parameters": {
        "gap_threshold": 0.01,
        "max_reclaim_days": 3,
    },
    "signal_semantics": {
        "entry_signal": 1,
        "exit_signal": -1,
        "hold_or_flat": 0,
    },
    "notes": "仅使用日线数据。由于无法观察日内路径，收复和再次跌破均以收盘价确认。信号在确认日收盘后产生。",
}


def trade_function(df):
    required = {"trade_date", "open", "close"}
    missing = sorted(required.difference(df.columns), key=str.casefold)
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(missing))

    result = df.copy()
    result["_original_order"] = np.arange(len(result))
    result["trade_date"] = pd.to_datetime(result["trade_date"])

    symbol_candidates = ("stock_code", "ts_code", "code", "symbol")
    symbol_col = next((name for name in symbol_candidates if name in result.columns), None)
    sort_columns = ([symbol_col] if symbol_col else []) + ["trade_date", "_original_order"]
    result = result.sort_values(sort_columns, kind="mergesort").reset_index(drop=True)

    gap_threshold = float(STRATEGY_META["parameters"]["gap_threshold"])
    max_reclaim_days = int(STRATEGY_META["parameters"]["max_reclaim_days"])

    result["prev_close"] = np.nan
    result["gap_down"] = False
    result["reclaim_confirmed"] = False
    result["entry_signal"] = False
    result["exit_signal"] = False
    result["signal"] = 0
    result["position"] = 0
    result["reclaim_level"] = np.nan

    if symbol_col:
        groups = result.groupby(symbol_col, sort=False, dropna=False).groups.values()
    else:
        groups = [result.index]

    for group_index in groups:
        indices = list(group_index)
        previous_close = np.nan
        active_gap_level = np.nan
        gap_age = 0
        in_position = False
        held_reclaim_level = np.nan

        for idx in indices:
            open_price = result.at[idx, "open"]
            close_price = result.at[idx, "close"]
            result.at[idx, "prev_close"] = previous_close

            prices_valid = pd.notna(open_price) and pd.notna(close_price)
            previous_valid = pd.notna(previous_close) and previous_close > 0

            if prices_valid and previous_valid:
                is_gap_down = open_price <= previous_close * (1.0 - gap_threshold)
                result.at[idx, "gap_down"] = bool(is_gap_down)

                if not in_position:
                    if is_gap_down:
                        active_gap_level = previous_close
                        gap_age = 0

                    if pd.notna(active_gap_level):
                        if close_price >= active_gap_level:
                            result.at[idx, "reclaim_confirmed"] = True
                            result.at[idx, "entry_signal"] = True
                            result.at[idx, "signal"] = 1
                            in_position = True
                            held_reclaim_level = active_gap_level
                            active_gap_level = np.nan
                            gap_age = 0
                        else:
                            gap_age += 1
                            if gap_age >= max_reclaim_days:
                                active_gap_level = np.nan
                                gap_age = 0
                elif close_price < held_reclaim_level:
                    result.at[idx, "exit_signal"] = True
                    result.at[idx, "signal"] = -1
                    in_position = False
                    held_reclaim_level = np.nan

            result.at[idx, "position"] = int(in_position)
            result.at[idx, "reclaim_level"] = held_reclaim_level

            if pd.notna(close_price):
                previous_close = close_price

    result = result.sort_values("_original_order", kind="mergesort")
    return result.drop(columns=["_original_order"]).reset_index(drop=True)
