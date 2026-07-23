import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "synchronized_acceleration_non_extreme",
    "description": "选择收益率、成交量和成交额同步加速，且当日涨幅不过度极端的A股。",
    "frequency": "daily",
    "required_columns": ["trade_date", "close", "volume", "amount"],
    "optional_columns": ["stock_code"],
    "output_column": "signal",
    "parameters": {
        "max_daily_return": 0.095,
        "top_quantile": 0.20,
        "minimum_history": 4
    },
    "uses_future_data": False
}


def trade_function(df):
    """Return the input rows with synchronized-acceleration scores and signals."""
    required = {"trade_date", "close", "volume", "amount"}
    missing = sorted(required.difference(df.columns), key=str.casefold)
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(missing))

    result = df.copy()
    result["_original_order"] = np.arange(len(result))
    result["trade_date"] = pd.to_datetime(result["trade_date"], errors="coerce")

    symbol_col = next(
        (col for col in ("stock_code", "ts_code", "symbol", "code") if col in result.columns),
        None,
    )
    if symbol_col is None:
        result["_strategy_symbol"] = "__single_series__"
        symbol_col = "_strategy_symbol"

    result = result.sort_values(
        [symbol_col, "trade_date"], kind="mergesort", na_position="last"
    )
    grouped = result.groupby(symbol_col, sort=False, observed=True)

    daily_return = grouped["close"].pct_change(fill_method=None)
    volume_growth = grouped["volume"].pct_change(fill_method=None)
    amount_growth = grouped["amount"].pct_change(fill_method=None)

    result["return_acceleration"] = daily_return - daily_return.groupby(
        result[symbol_col], sort=False
    ).shift(1)
    result["volume_acceleration"] = volume_growth - volume_growth.groupby(
        result[symbol_col], sort=False
    ).shift(1)
    result["amount_acceleration"] = amount_growth - amount_growth.groupby(
        result[symbol_col], sort=False
    ).shift(1)
    result["daily_return"] = daily_return

    acceleration_columns = [
        "return_acceleration",
        "volume_acceleration",
        "amount_acceleration",
    ]
    valid = (
        result[acceleration_columns].replace([np.inf, -np.inf], np.nan).notna().all(axis=1)
        & (result[acceleration_columns] > 0).all(axis=1)
        & result["daily_return"].gt(0)
        & result["daily_return"].le(STRATEGY_META["parameters"]["max_daily_return"])
        & result["volume"].gt(0)
        & result["amount"].gt(0)
    )

    date_groups = result.groupby("trade_date", sort=False, observed=True)
    percentile_scores = []
    for column in acceleration_columns:
        percentile_scores.append(date_groups[column].rank(pct=True, method="average"))
    result["acceleration_score"] = sum(percentile_scores) / len(percentile_scores)

    score_cutoff = 1.0 - STRATEGY_META["parameters"]["top_quantile"]
    result["signal"] = valid & result["acceleration_score"].ge(score_cutoff)

    result = result.sort_values("_original_order", kind="mergesort")
    result = result.drop(columns=["_original_order", "_strategy_symbol"], errors="ignore")
    return result
