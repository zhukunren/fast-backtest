import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "multi_period_return_drawdown_strength",
    "description": "根据多周期收益和回撤构建相对强弱评分，优先选择收益较高且回撤较小的股票。",
    "frequency": "daily",
    "lookback_periods": [20, 60, 120],
    "return_weights": [0.45, 0.35, 0.20],
    "drawdown_penalty": 0.40,
    "selection_quantile": 0.90,
    "uses_only_lagged_data": True,
}


def _find_column(columns, candidates):
    lookup = {str(column).casefold(): column for column in columns}
    for candidate in candidates:
        if candidate.casefold() in lookup:
            return lookup[candidate.casefold()]
    raise ValueError("Missing required column; expected one of: " + ", ".join(candidates))


def trade_function(df):
    if not isinstance(df, pd.DataFrame):
        raise TypeError("df must be a pandas DataFrame")
    if df.empty:
        result = df.copy()
        result["strength_score"] = pd.Series(dtype=float)
        result["signal"] = pd.Series(dtype=bool)
        result["target_weight"] = pd.Series(dtype=float)
        return result

    date_col = _find_column(df.columns, ["trade_date", "date", "datetime"])
    code_col = _find_column(df.columns, ["stock_code", "ts_code", "symbol", "code", "ticker"])
    close_col = _find_column(df.columns, ["close", "close_price", "adj_close"])

    result = df.copy()
    result["_original_order"] = np.arange(len(result))
    result[date_col] = pd.to_datetime(result[date_col], errors="coerce")
    result[close_col] = pd.to_numeric(result[close_col], errors="coerce")
    result = result.sort_values([code_col, date_col, "_original_order"], kind="mergesort")

    grouped = result.groupby(code_col, sort=False, observed=True)
    lagged_close = grouped[close_col].shift(1)
    valid_close = lagged_close.where(lagged_close > 0)

    periods = STRATEGY_META["lookback_periods"]
    return_weights = STRATEGY_META["return_weights"]
    return_columns = []
    drawdown_columns = []

    for period in periods:
        prior_close = valid_close.groupby(result[code_col], sort=False, observed=True).shift(period)
        return_col = "return_" + str(period) + "d"
        drawdown_col = "drawdown_" + str(period) + "d"
        result[return_col] = valid_close.div(prior_close).sub(1.0)

        rolling_high = valid_close.groupby(
            result[code_col], sort=False, observed=True
        ).transform(lambda series: series.rolling(period, min_periods=period).max())
        result[drawdown_col] = valid_close.div(rolling_high).sub(1.0)
        return_columns.append(return_col)
        drawdown_columns.append(drawdown_col)

    date_groups = result.groupby(date_col, sort=False, observed=True)
    return_score = pd.Series(0.0, index=result.index)
    drawdown_score = pd.Series(0.0, index=result.index)

    for weight, return_col, drawdown_col in zip(
        return_weights, return_columns, drawdown_columns
    ):
        return_rank = date_groups[return_col].rank(pct=True, method="average")
        small_drawdown_rank = date_groups[drawdown_col].rank(
            pct=True, method="average", ascending=True
        )
        return_score = return_score.add(weight * return_rank, fill_value=0.0)
        drawdown_score = drawdown_score.add(weight * small_drawdown_rank, fill_value=0.0)

    complete_history = result[return_columns + drawdown_columns].notna().all(axis=1)
    result["strength_score"] = (
        return_score
        + STRATEGY_META["drawdown_penalty"] * drawdown_score
    ).where(complete_history)

    score_rank = result.groupby(date_col, sort=False, observed=True)[
        "strength_score"
    ].rank(pct=True, method="first", ascending=True)
    result["signal"] = complete_history & (
        score_rank >= STRATEGY_META["selection_quantile"]
    )

    selected_count = result["signal"].groupby(result[date_col], sort=False).transform("sum")
    result["target_weight"] = np.where(
        result["signal"] & selected_count.gt(0),
        1.0 / selected_count,
        0.0,
    )

    result = result.sort_values("_original_order", kind="mergesort")
    return result.drop(columns=["_original_order"])
