import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "main_fund_flow_strength_improvement",
    "market": "A-share",
    "frequency": "daily",
    "description": "以主力净流入金额除以成交额衡量资金流强度，连续改善且为正时买入，转负时退出。",
    "required_fields": ["trade_date", "主力净流入金额", "成交额"],
    "signal_semantics": {"1": "buy", "0": "hold", "-1": "sell"},
    "parameters": {"improvement_days": 3},
}


def _find_column(df, candidates, field_name):
    for column in candidates:
        if column in df.columns:
            return column
    raise ValueError(f"Missing required field: {field_name}")


def trade_function(df):
    """Calculate close-based trading signals without using future data."""
    if not isinstance(df, pd.DataFrame):
        raise TypeError("df must be a pandas DataFrame")

    result = df.copy()
    if result.empty:
        result["fund_flow_strength"] = pd.Series(dtype="float64")
        result["signal"] = pd.Series(dtype="int8")
        result["position"] = pd.Series(dtype="int8")
        return result

    date_col = _find_column(
        result,
        ["trade_date", "交易日期", "date", "日期"],
        "trade_date",
    )
    inflow_col = _find_column(
        result,
        ["主力净流入金额", "main_net_inflow", "main_fund_net_inflow", "主力净流入"],
        "主力净流入金额",
    )
    turnover_col = _find_column(
        result,
        ["成交额", "turnover_amount", "amount"],
        "成交额",
    )

    result["_original_order"] = np.arange(len(result))
    result = result.sort_values(
        [date_col, "_original_order"], kind="mergesort"
    ).reset_index(drop=True)

    net_inflow = pd.to_numeric(result[inflow_col], errors="coerce")
    turnover = pd.to_numeric(result[turnover_col], errors="coerce")
    valid_turnover = turnover.where(turnover > 0)
    strength = (net_inflow / valid_turnover).replace([np.inf, -np.inf], np.nan)
    result["fund_flow_strength"] = strength

    improving = (
        strength.notna()
        & strength.shift(1).notna()
        & strength.shift(2).notna()
        & strength.gt(strength.shift(1))
        & strength.shift(1).gt(strength.shift(2))
        & strength.gt(0)
    )
    exit_condition = strength.notna() & strength.lt(0)

    signals = np.zeros(len(result), dtype=np.int8)
    positions = np.zeros(len(result), dtype=np.int8)
    holding = False

    for i in range(len(result)):
        if holding and bool(exit_condition.iloc[i]):
            signals[i] = -1
            holding = False
        elif not holding and bool(improving.iloc[i]):
            signals[i] = 1
            holding = True
        positions[i] = 1 if holding else 0

    result["signal"] = signals
    result["position"] = positions
    result = result.sort_values("_original_order", kind="mergesort")
    result = result.drop(columns=["_original_order"])
    result.index = df.index
    return result
