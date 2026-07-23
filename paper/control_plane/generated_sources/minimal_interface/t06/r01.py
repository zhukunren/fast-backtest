from __future__ import annotations

import pandas as pd


STRATEGY_META = {
    "name": "gap_down_fast_reclaim",
    "market": "A-share",
    "frequency": "daily",
    "description": "识别向下跳空后快速收复前收盘价的股票，连续两日收于该价位之上后买入，再次跌破时退出。",
    "required_columns": ["open", "close"],
    "optional_columns": ["trade_date", "symbol", "code", "ts_code"],
    "parameters": {
        "min_gap_down": 0.01,
        "max_reclaim_days": 3,
        "confirmation_closes": 2,
    },
    "signal_columns": {
        "entry_signal": "1 表示当日收盘确认买入",
        "exit_signal": "1 表示当日收盘退出",
        "signal": "1 表示买入，-1 表示退出，0 表示无操作",
        "position": "收盘执行信号后的目标持仓状态",
    },
}


def _run_single_stock(group: pd.DataFrame) -> pd.DataFrame:
    result = group.copy()
    previous_close = result["close"].shift(1)
    gap_down = (
        previous_close.notna()
        & result["open"].notna()
        & (result["open"] <= previous_close * (1.0 - STRATEGY_META["parameters"]["min_gap_down"]))
    )

    entry_signal = pd.Series(0, index=result.index, dtype="int8")
    exit_signal = pd.Series(0, index=result.index, dtype="int8")
    position = pd.Series(0, index=result.index, dtype="int8")
    gap_reference = pd.Series(float("nan"), index=result.index, dtype="float64")

    in_position = False
    active_reference = None
    candidate_age = 0
    reclaim_streak = 0

    for index in result.index:
        close = result.at[index, "close"]

        if in_position:
            gap_reference.at[index] = active_reference
            if pd.notna(close) and close < active_reference:
                exit_signal.at[index] = 1
                in_position = False
                active_reference = None
                candidate_age = 0
                reclaim_streak = 0
            position.at[index] = int(in_position)
            continue

        if bool(gap_down.at[index]):
            active_reference = float(previous_close.at[index])
            candidate_age = 1
            reclaim_streak = 0
        elif active_reference is not None:
            candidate_age += 1

        if active_reference is None:
            continue

        gap_reference.at[index] = active_reference
        if pd.notna(close) and close >= active_reference:
            reclaim_streak += 1
        else:
            reclaim_streak = 0

        if reclaim_streak >= STRATEGY_META["parameters"]["confirmation_closes"]:
            entry_signal.at[index] = 1
            in_position = True
            position.at[index] = 1
        elif candidate_age >= STRATEGY_META["parameters"]["max_reclaim_days"]:
            active_reference = None
            candidate_age = 0
            reclaim_streak = 0

    result["gap_reference"] = gap_reference
    result["entry_signal"] = entry_signal
    result["exit_signal"] = exit_signal
    result["signal"] = (entry_signal - exit_signal).astype("int8")
    result["position"] = position
    return result


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    """Return daily entry, exit, signal, and position columns without look-ahead data."""
    missing = {"open", "close"}.difference(df.columns)
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(sorted(missing, key=str.casefold)))

    result = df.copy()
    result["_strategy_input_order"] = range(len(result))

    symbol_column = next(
        (column for column in ("symbol", "code", "ts_code") if column in result.columns),
        None,
    )
    sort_columns = []
    if symbol_column is not None:
        sort_columns.append(symbol_column)
    if "trade_date" in result.columns:
        sort_columns.append("trade_date")
    sort_columns.append("_strategy_input_order")
    result = result.sort_values(sort_columns, kind="mergesort").reset_index(drop=True)

    if symbol_column is None:
        result = _run_single_stock(result)
    else:
        result = (
            result.groupby(symbol_column, sort=False, group_keys=False, dropna=False)
            .apply(_run_single_stock)
            .reset_index(drop=True)
        )

    result = result.sort_values("_strategy_input_order", kind="mergesort")
    result = result.drop(columns="_strategy_input_order")
    result.index = df.index
    return result
