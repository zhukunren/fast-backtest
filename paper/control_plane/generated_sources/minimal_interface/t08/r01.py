import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "multi_period_momentum_with_reversal_penalty",
    "market": "A_share",
    "frequency": "daily",
    "description": "Combine 5-day, 20-day, and 60-day returns into a multi-period momentum score and reduce the score when short-term momentum reverses against the medium- and long-term trend.",
    "required_columns": ["trade_date", "close"],
    "output_columns": [
        "return_5d",
        "return_20d",
        "return_60d",
        "momentum_score",
        "reversal_penalty",
        "factor_score",
        "signal",
    ],
    "higher_score_is_better": True,
    "lookahead": False,
}


def _cross_sectional_zscore(values):
    values = pd.to_numeric(values, errors="coerce")
    mean = values.mean()
    std = values.std(ddof=0)
    if not np.isfinite(std) or std == 0:
        return pd.Series(0.0, index=values.index).where(values.notna())
    return (values - mean) / std


def trade_function(df):
    if not isinstance(df, pd.DataFrame):
        raise TypeError("df must be a pandas DataFrame")

    required = {"trade_date", "close"}
    missing = sorted(required.difference(df.columns), key=str.casefold)
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(missing))

    result = df.copy()
    result["_original_order"] = np.arange(len(result))
    result["trade_date"] = pd.to_datetime(result["trade_date"], errors="coerce")
    result["close"] = pd.to_numeric(result["close"], errors="coerce")

    symbol_column = next(
        (
            column
            for column in ("stock_code", "ts_code", "code", "symbol")
            if column in result.columns
        ),
        None,
    )

    sort_columns = ["trade_date"]
    if symbol_column is not None:
        sort_columns = [symbol_column, "trade_date"]
    result = result.sort_values(sort_columns, kind="mergesort")

    if symbol_column is None:
        grouped_close = result["close"]
        result["return_5d"] = grouped_close.pct_change(5, fill_method=None)
        result["return_20d"] = grouped_close.pct_change(20, fill_method=None)
        result["return_60d"] = grouped_close.pct_change(60, fill_method=None)
    else:
        close_groups = result.groupby(symbol_column, sort=False, observed=True)["close"]
        result["return_5d"] = close_groups.pct_change(5, fill_method=None)
        result["return_20d"] = close_groups.pct_change(20, fill_method=None)
        result["return_60d"] = close_groups.pct_change(60, fill_method=None)

    return_columns = ["return_5d", "return_20d", "return_60d"]
    for column in return_columns:
        result[column] = result[column].replace([np.inf, -np.inf], np.nan)
        result[column + "_z"] = result.groupby(
            "trade_date", sort=False, observed=True
        )[column].transform(_cross_sectional_zscore)

    result["momentum_score"] = (
        0.25 * result["return_5d_z"]
        + 0.35 * result["return_20d_z"]
        + 0.40 * result["return_60d_z"]
    )

    established_trend = (
        0.45 * result["return_20d_z"] + 0.55 * result["return_60d_z"]
    )
    reversal = (
        result["return_5d_z"].notna()
        & established_trend.notna()
        & (np.sign(result["return_5d_z"]) != np.sign(established_trend))
        & (np.sign(established_trend) != 0)
    )
    result["reversal_penalty"] = np.where(
        reversal,
        0.50 * np.minimum(result["return_5d_z"].abs(), 3.0),
        0.0,
    )
    result["factor_score"] = result["momentum_score"] - result["reversal_penalty"]

    result["signal"] = result.groupby(
        "trade_date", sort=False, observed=True
    )["factor_score"].rank(method="average", pct=True)

    result.loc[result[return_columns].isna().any(axis=1), [
        "momentum_score",
        "reversal_penalty",
        "factor_score",
        "signal",
    ]] = np.nan

    result = result.sort_values("_original_order", kind="mergesort")
    result = result.drop(
        columns=["_original_order", "return_5d_z", "return_20d_z", "return_60d_z"]
    )
    return result
