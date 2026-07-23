import pandas as pd


STRATEGY_META = {
    "name": "trend_with_stock_drawdown_filter",
    "market": "A-share",
    "frequency": "daily",
    "description": "中期均线趋势策略，并在收盘价相对近期高点回撤过大时退出。",
    "parameters": {
        "fast_window": 20,
        "slow_window": 60,
        "high_window": 60,
        "max_drawdown": 0.12,
    },
    "required_columns": ["trade_date", "close"],
    "signal_column": "signal",
}


def trade_function(df):
    required = {"trade_date", "close"}
    missing = required.difference(df.columns)
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(sorted(missing)))

    result = df.copy()
    result["_original_order"] = range(len(result))

    group_columns = [column for column in ("stock_code", "ts_code", "symbol", "code") if column in result.columns]
    group_column = group_columns[0] if group_columns else None
    sort_columns = ([group_column] if group_column else []) + ["trade_date"]
    result = result.sort_values(sort_columns, kind="mergesort")
    result["close"] = pd.to_numeric(result["close"], errors="coerce")

    fast_window = STRATEGY_META["parameters"]["fast_window"]
    slow_window = STRATEGY_META["parameters"]["slow_window"]
    high_window = STRATEGY_META["parameters"]["high_window"]
    max_drawdown = STRATEGY_META["parameters"]["max_drawdown"]

    def calculate(group):
        group = group.copy()
        close = group["close"]
        group["fast_ma"] = close.rolling(fast_window, min_periods=fast_window).mean()
        group["slow_ma"] = close.rolling(slow_window, min_periods=slow_window).mean()
        group["recent_high"] = close.rolling(high_window, min_periods=1).max()
        group["drawdown_from_high"] = close.div(group["recent_high"]).sub(1.0)

        trend_ok = (close > group["slow_ma"]) & (group["fast_ma"] > group["slow_ma"])
        drawdown_ok = group["drawdown_from_high"] > -max_drawdown
        group["signal"] = (trend_ok & drawdown_ok).fillna(False).astype("int8")
        return group

    if group_column:
        result = result.groupby(group_column, sort=False, group_keys=False).apply(calculate)
    else:
        result = calculate(result)

    result = result.sort_values("_original_order", kind="mergesort")
    return result.drop(columns=["_original_order"])
