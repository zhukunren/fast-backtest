import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "synchronized_acceleration",
    "description": "选择收益率、成交量和成交额同步加速，且当日涨幅温和的股票。",
    "frequency": "daily",
    "lookahead": False,
    "output_columns": ["signal", "strategy_score"],
    "parameters": {
        "max_daily_return": 0.07,
        "selection_percentile": 0.20,
    },
}


def _find_column(df, candidates, field_name):
    for column in candidates:
        if column in df.columns:
            return column
    raise ValueError(f"Missing required field {field_name}; expected one of {candidates}")


def trade_function(df):
    """Return a copy of df with boolean signal and cross-sectional strategy_score."""
    if not isinstance(df, pd.DataFrame):
        raise TypeError("df must be a pandas DataFrame")

    result = df.copy()
    if result.empty:
        result["signal"] = pd.Series(False, index=result.index, dtype=bool)
        result["strategy_score"] = pd.Series(np.nan, index=result.index, dtype=float)
        return result

    date_col = _find_column(
        result, ("trade_date", "date", "交易日期"), "trade_date"
    )
    symbol_col = _find_column(
        result,
        ("stock_code", "ts_code", "symbol", "code", "证券代码", "股票代码"),
        "stock identifier",
    )
    close_col = _find_column(
        result, ("close", "close_price", "收盘价"), "close"
    )
    volume_col = _find_column(
        result, ("volume", "vol", "成交量"), "volume"
    )
    amount_col = _find_column(
        result, ("amount", "turnover", "成交额"), "amount"
    )

    result["_strategy_row_order"] = np.arange(len(result), dtype=np.int64)
    result[date_col] = pd.to_datetime(result[date_col], errors="coerce")
    result = result.sort_values(
        [symbol_col, date_col, "_strategy_row_order"], kind="mergesort"
    )

    close = pd.to_numeric(result[close_col], errors="coerce")
    volume = pd.to_numeric(result[volume_col], errors="coerce")
    amount = pd.to_numeric(result[amount_col], errors="coerce")
    groups = result[symbol_col]

    daily_return = close.groupby(groups, sort=False).pct_change(fill_method=None)
    previous_return = daily_return.groupby(groups, sort=False).shift(1)
    return_two_days_ago = daily_return.groupby(groups, sort=False).shift(2)

    volume_growth = volume.groupby(groups, sort=False).pct_change(fill_method=None)
    previous_volume_growth = volume_growth.groupby(groups, sort=False).shift(1)
    amount_growth = amount.groupby(groups, sort=False).pct_change(fill_method=None)
    previous_amount_growth = amount_growth.groupby(groups, sort=False).shift(1)

    return_acceleration = daily_return - previous_return
    previous_return_acceleration = previous_return - return_two_days_ago
    volume_acceleration = volume_growth - previous_volume_growth
    amount_acceleration = amount_growth - previous_amount_growth

    finite_inputs = (
        np.isfinite(daily_return)
        & np.isfinite(return_acceleration)
        & np.isfinite(previous_return_acceleration)
        & np.isfinite(volume_growth)
        & np.isfinite(volume_acceleration)
        & np.isfinite(amount_growth)
        & np.isfinite(amount_acceleration)
    )

    eligible = (
        finite_inputs
        & (daily_return > 0.0)
        & (daily_return <= STRATEGY_META["parameters"]["max_daily_return"])
        & (return_acceleration > 0.0)
        & (previous_return_acceleration > 0.0)
        & (volume_growth > 0.0)
        & (volume_acceleration > 0.0)
        & (amount_growth > 0.0)
        & (amount_acceleration > 0.0)
        & (volume > 0.0)
        & (amount > 0.0)
    )

    components = pd.DataFrame(
        {
            "return_acceleration": return_acceleration,
            "volume_acceleration": volume_acceleration,
            "amount_acceleration": amount_acceleration,
        },
        index=result.index,
    )
    ranked_components = components.groupby(result[date_col], sort=False).rank(
        method="average", pct=True
    )
    score = ranked_components.mean(axis=1).where(eligible)
    score_rank = score.groupby(result[date_col], sort=False).rank(
        method="first", pct=True, ascending=False
    )

    result["strategy_score"] = score
    result["signal"] = (
        eligible
        & score_rank.le(STRATEGY_META["parameters"]["selection_percentile"])
    ).fillna(False)

    result = result.sort_values("_strategy_row_order", kind="mergesort")
    result = result.drop(columns=["_strategy_row_order"])
    result.index = df.index
    return result
