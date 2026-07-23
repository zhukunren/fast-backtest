from __future__ import annotations

import pandas as pd


STRATEGY_META = {
    "name": "main_flow_strength_continuous_improvement",
    "market": "A-share",
    "frequency": "daily",
    "description": "Use main-force net inflow divided by turnover as flow strength; enter after three consecutive improvements while strength is positive, and exit when strength turns negative.",
    "required_columns": ["trade_date", "main_net_inflow", "amount"],
    "parameters": {
        "improvement_days": 3,
        "minimum_turnover": 0.0,
    },
    "signal_columns": ["flow_strength", "entry_signal", "exit_signal", "target_position"],
}


def _resolve_column(df: pd.DataFrame, candidates: tuple[str, ...], label: str) -> str:
    for column in candidates:
        if column in df.columns:
            return column
    raise ValueError(f"Missing {label} column; expected one of: {', '.join(candidates)}")


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    """Generate causal daily entry, exit, and target-position signals."""
    if not isinstance(df, pd.DataFrame):
        raise TypeError("df must be a pandas DataFrame")

    result = df.copy()
    if result.empty:
        for column, dtype in (
            ("flow_strength", "float64"),
            ("entry_signal", "bool"),
            ("exit_signal", "bool"),
            ("target_position", "int8"),
        ):
            result[column] = pd.Series(index=result.index, dtype=dtype)
        return result

    date_col = _resolve_column(result, ("trade_date", "date"), "trade date")
    inflow_col = _resolve_column(
        result,
        (
            "main_net_inflow",
            "main_net_inflow_amount",
            "net_main_inflow",
            "main_force_net_inflow",
            "主力净流入金额",
            "主力净流入",
        ),
        "main-force net inflow",
    )
    amount_col = _resolve_column(
        result,
        ("amount", "turnover", "turnover_amount", "成交额"),
        "turnover amount",
    )

    symbol_col = next(
        (column for column in ("ts_code", "symbol", "stock_code", "code", "证券代码") if column in result.columns),
        None,
    )
    original_order_col = "__strategy_original_order__"
    while original_order_col in result.columns:
        original_order_col += "_"
    result[original_order_col] = range(len(result))

    sort_columns = [date_col]
    if symbol_col is not None:
        sort_columns = [symbol_col, date_col]
    result = result.sort_values(sort_columns, kind="mergesort").copy()

    inflow = pd.to_numeric(result[inflow_col], errors="coerce")
    amount = pd.to_numeric(result[amount_col], errors="coerce")
    valid_amount = amount.where(amount > STRATEGY_META["parameters"]["minimum_turnover"])
    result["flow_strength"] = (inflow / valid_amount).replace([float("inf"), float("-inf")], pd.NA)

    if symbol_col is None:
        groups = [(None, result)]
    else:
        groups = result.groupby(symbol_col, sort=False, dropna=False)

    result["entry_signal"] = False
    result["exit_signal"] = False
    result["target_position"] = 0
    improvement_days = int(STRATEGY_META["parameters"]["improvement_days"])

    for _, group in groups:
        strength = group["flow_strength"]
        improving = strength.diff().gt(0)
        improvement_count = improving.astype("int8").rolling(
            window=improvement_days - 1,
            min_periods=improvement_days - 1,
        ).sum()
        raw_entry = strength.gt(0) & improvement_count.eq(improvement_days - 1)
        raw_exit = strength.lt(0)

        position = 0
        entries = []
        exits = []
        positions = []
        for enter_now, exit_now in zip(raw_entry.fillna(False), raw_exit.fillna(False)):
            entry = bool(enter_now and position == 0)
            exit_ = bool(exit_now and position == 1)
            if exit_:
                position = 0
            elif entry:
                position = 1
            entries.append(entry)
            exits.append(exit_)
            positions.append(position)

        result.loc[group.index, "entry_signal"] = entries
        result.loc[group.index, "exit_signal"] = exits
        result.loc[group.index, "target_position"] = positions

    result["entry_signal"] = result["entry_signal"].astype(bool)
    result["exit_signal"] = result["exit_signal"].astype(bool)
    result["target_position"] = result["target_position"].astype("int8")
    result = result.sort_values(original_order_col, kind="mergesort").drop(columns=original_order_col)
    return result
