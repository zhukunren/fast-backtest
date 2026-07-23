import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "multi_period_return_drawdown_strength",
    "description": "根据多周期收益和区间最大回撤形成相对强弱评分，优先选择收益高且回撤小的股票。",
    "frequency": "daily",
    "market": "A-share",
    "lookback_periods": [20, 60, 120],
    "return_weights": [0.5, 0.3, 0.2],
    "drawdown_weights": [0.5, 0.3, 0.2],
    "selection_fraction": 0.1,
    "minimum_history": 121,
    "uses_future_data": False,
}


def _resolve_column(df, candidates, purpose):
    for column in candidates:
        if column in df.columns:
            return column
    raise ValueError(
        "trade_function requires a {} column; expected one of: {}".format(
            purpose, ", ".join(candidates)
        )
    )


def _rolling_max_drawdown(values):
    prices = np.asarray(values, dtype=float)
    if prices.size == 0 or not np.isfinite(prices).all() or np.any(prices <= 0):
        return np.nan
    running_peak = np.maximum.accumulate(prices)
    drawdowns = prices / running_peak - 1.0
    return float(-np.min(drawdowns))


def trade_function(df):
    if not isinstance(df, pd.DataFrame):
        raise TypeError("trade_function expects a pandas DataFrame")

    result = df.copy()
    if result.empty:
        result["strength_score"] = pd.Series(dtype=float)
        result["trade_signal"] = pd.Series(dtype=np.int8)
        return result

    date_col = _resolve_column(
        result, ("trade_date", "date", "datetime"), "trade date"
    )
    symbol_col = _resolve_column(
        result, ("ts_code", "stock_code", "symbol", "code"), "security identifier"
    )
    close_col = _resolve_column(
        result, ("close", "adj_close", "close_price"), "close price"
    )

    result["_strategy_input_order"] = np.arange(len(result))
    result[date_col] = pd.to_datetime(result[date_col], errors="coerce")
    result[close_col] = pd.to_numeric(result[close_col], errors="coerce")
    result = result.sort_values(
        [symbol_col, date_col, "_strategy_input_order"], kind="mergesort"
    )

    grouped_close = result.groupby(symbol_col, sort=False)[close_col]
    periods = STRATEGY_META["lookback_periods"]
    return_weights = STRATEGY_META["return_weights"]
    drawdown_weights = STRATEGY_META["drawdown_weights"]

    return_columns = []
    drawdown_columns = []
    for period in periods:
        return_col = "return_{}d".format(period)
        drawdown_col = "max_drawdown_{}d".format(period)
        result[return_col] = grouped_close.pct_change(period, fill_method=None)
        result[drawdown_col] = grouped_close.transform(
            lambda series, window=period + 1: series.rolling(
                window=window, min_periods=window
            ).apply(_rolling_max_drawdown, raw=True)
        )
        return_columns.append(return_col)
        drawdown_columns.append(drawdown_col)

    result = result.sort_values(
        [date_col, symbol_col, "_strategy_input_order"], kind="mergesort"
    )

    component_columns = []
    for return_col, drawdown_col, return_weight, drawdown_weight in zip(
        return_columns, drawdown_columns, return_weights, drawdown_weights
    ):
        return_rank = result.groupby(date_col, sort=False)[return_col].rank(
            method="average", pct=True
        )
        low_drawdown_rank = result.groupby(date_col, sort=False)[drawdown_col].rank(
            method="average", pct=True, ascending=False
        )
        component_col = "_component_{}".format(return_col.split("_")[1])
        result[component_col] = (
            return_weight * return_rank + drawdown_weight * low_drawdown_rank
        ) / (return_weight + drawdown_weight)
        component_columns.append(component_col)

    period_weights = np.asarray(return_weights, dtype=float)
    weighted_components = result[component_columns].mul(period_weights, axis=1)
    valid_weights = result[component_columns].notna().mul(period_weights, axis=1)
    weight_sum = valid_weights.sum(axis=1)
    result["strength_score"] = weighted_components.sum(axis=1).div(
        weight_sum.where(weight_sum > 0)
    )

    complete_history = result[return_columns + drawdown_columns].notna().all(axis=1)
    daily_score_rank = result["strength_score"].where(complete_history).groupby(
        result[date_col], sort=False
    ).rank(method="first", pct=True)
    cutoff = 1.0 - STRATEGY_META["selection_fraction"]
    result["trade_signal"] = (
        complete_history & daily_score_rank.gt(cutoff)
    ).astype(np.int8)

    result = result.sort_values("_strategy_input_order", kind="mergesort")
    result = result.drop(columns=component_columns + ["_strategy_input_order"])
    return result
