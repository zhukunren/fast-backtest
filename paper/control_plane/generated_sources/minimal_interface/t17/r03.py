import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "multi_period_return_drawdown_strength",
    "description": "根据多周期收益与区间最大回撤构建相对强弱评分，优先选择收益高且回撤小的股票。",
    "frequency": "daily",
    "market": "A-share",
    "required_columns": ["trade_date", "close"],
    "optional_columns": ["stock_code", "ts_code", "symbol", "code"],
    "lookback_periods": [20, 60, 120],
    "higher_score_is_better": True,
}


def _resolve_column(df, candidates, required=True):
    for column in candidates:
        if column in df.columns:
            return column
    if required:
        raise ValueError("Missing required column; expected one of: " + ", ".join(candidates))
    return None


def _rolling_max_drawdown(close, window):
    def max_drawdown(values):
        values = np.asarray(values, dtype=float)
        if values.size < 2 or not np.isfinite(values).all():
            return np.nan
        running_peak = np.maximum.accumulate(values)
        drawdowns = values / running_peak - 1.0
        return float(-np.min(drawdowns))

    return close.rolling(window=window + 1, min_periods=window + 1).apply(
        max_drawdown,
        raw=True,
    )


def trade_function(df):
    if not isinstance(df, pd.DataFrame):
        raise TypeError("df must be a pandas DataFrame")

    result = df.copy()
    if result.empty:
        result["strength_score"] = pd.Series(dtype=float)
        result["strength_rank"] = pd.Series(dtype=float)
        result["signal"] = pd.Series(dtype=int)
        return result

    date_col = _resolve_column(result, ["trade_date", "date", "datetime"])
    close_col = _resolve_column(result, ["close", "close_price"])
    code_col = _resolve_column(
        result,
        ["stock_code", "ts_code", "symbol", "code", "security_id"],
        required=False,
    )

    result[date_col] = pd.to_datetime(result[date_col], errors="coerce")
    result[close_col] = pd.to_numeric(result[close_col], errors="coerce")
    result["__original_order"] = np.arange(len(result))

    sort_columns = [date_col] if code_col is None else [code_col, date_col]
    result = result.sort_values(sort_columns, kind="mergesort").copy()

    if code_col is None:
        groups = [(None, result)]
    else:
        groups = result.groupby(code_col, sort=False, dropna=False)

    periods = (20, 60, 120)
    return_weights = {20: 0.50, 60: 0.30, 120: 0.20}
    drawdown_weights = {20: 0.20, 60: 0.30, 120: 0.50}

    for period in periods:
        result[f"return_{period}d"] = np.nan
        result[f"max_drawdown_{period}d"] = np.nan

    for _, group in groups:
        close = group[close_col].where(group[close_col] > 0)
        for period in periods:
            result.loc[group.index, f"return_{period}d"] = close.pct_change(
                periods=period,
                fill_method=None,
            )
            result.loc[group.index, f"max_drawdown_{period}d"] = _rolling_max_drawdown(
                close,
                period,
            )

    return_components = []
    drawdown_components = []
    for period in periods:
        return_rank = result.groupby(date_col, dropna=False)[f"return_{period}d"].rank(
            pct=True,
            method="average",
        )
        drawdown_rank = result.groupby(date_col, dropna=False)[f"max_drawdown_{period}d"].rank(
            pct=True,
            method="average",
            ascending=False,
        )
        return_components.append(return_rank * return_weights[period])
        drawdown_components.append(drawdown_rank * drawdown_weights[period])

    result["return_strength"] = sum(return_components)
    result["drawdown_strength"] = sum(drawdown_components)
    result["strength_score"] = (
        0.65 * result["return_strength"] + 0.35 * result["drawdown_strength"]
    )

    valid = result[[f"return_{period}d" for period in periods]].notna().all(axis=1)
    valid &= result[[f"max_drawdown_{period}d" for period in periods]].notna().all(axis=1)
    result.loc[~valid, "strength_score"] = np.nan

    result["strength_rank"] = result.groupby(date_col, dropna=False)["strength_score"].rank(
        pct=True,
        method="first",
        ascending=False,
    )
    result["signal"] = (valid & result["strength_rank"].le(0.10)).astype(int)

    result = result.sort_values("__original_order", kind="mergesort")
    result = result.drop(columns=["__original_order"])
    return result
