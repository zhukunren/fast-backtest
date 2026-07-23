import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "multi_period_momentum_reversal_adjusted",
    "market": "A-share",
    "frequency": "daily",
    "lookback_days": [5, 20, 60],
    "description": "Combine 5-, 20-, and 60-day returns into a multi-period momentum score and reduce the score when short-term momentum reverses the medium- and long-term trend.",
    "required_columns": ["trade_date", "close"],
    "output_columns": [
        "return_5d",
        "return_20d",
        "return_60d",
        "momentum_score_raw",
        "short_term_reversal",
        "reversal_penalty",
        "strategy_score",
    ],
}


def _cross_sectional_zscore(values):
    values = pd.to_numeric(values, errors="coerce")
    mean = values.mean()
    std = values.std(ddof=0)
    if not np.isfinite(std) or std <= 0:
        return pd.Series(0.0, index=values.index).where(values.notna())
    return ((values - mean) / std).clip(-3.0, 3.0)


def trade_function(df):
    if not isinstance(df, pd.DataFrame):
        raise TypeError("df must be a pandas DataFrame")
    if "trade_date" not in df.columns or "close" not in df.columns:
        raise ValueError("df must contain trade_date and close columns")

    result = df.copy()
    result["_original_order"] = np.arange(len(result))
    result["trade_date"] = pd.to_datetime(result["trade_date"], errors="coerce")
    result["close"] = pd.to_numeric(result["close"], errors="coerce")

    security_column = next(
        (
            column
            for column in ("stock_code", "ts_code", "code", "symbol")
            if column in result.columns
        ),
        None,
    )
    sort_columns = ([security_column] if security_column else []) + ["trade_date"]
    result = result.sort_values(sort_columns, kind="mergesort")

    if security_column:
        close_groups = result.groupby(security_column, sort=False, dropna=False)["close"]
        result["return_5d"] = close_groups.pct_change(5, fill_method=None)
        result["return_20d"] = close_groups.pct_change(20, fill_method=None)
        result["return_60d"] = close_groups.pct_change(60, fill_method=None)
    else:
        result["return_5d"] = result["close"].pct_change(5, fill_method=None)
        result["return_20d"] = result["close"].pct_change(20, fill_method=None)
        result["return_60d"] = result["close"].pct_change(60, fill_method=None)

    return_columns = ["return_5d", "return_20d", "return_60d"]
    if security_column:
        for column in return_columns:
            result[f"_{column}_z"] = result.groupby(
                "trade_date", sort=False, dropna=False
            )[column].transform(_cross_sectional_zscore)
    else:
        for column in return_columns:
            rolling_mean = result[column].rolling(60, min_periods=20).mean()
            rolling_std = result[column].rolling(60, min_periods=20).std(ddof=0)
            result[f"_{column}_z"] = (
                (result[column] - rolling_mean) / rolling_std.replace(0.0, np.nan)
            ).clip(-3.0, 3.0)

    result["momentum_score_raw"] = (
        0.20 * result["_return_5d_z"]
        + 0.35 * result["_return_20d_z"]
        + 0.45 * result["_return_60d_z"]
    )

    established_trend = 0.45 * result["_return_20d_z"] + 0.55 * result["_return_60d_z"]
    result["short_term_reversal"] = (
        (result["return_5d"] * established_trend < 0)
        & result["return_5d"].notna()
        & established_trend.notna()
    )
    result["reversal_penalty"] = np.where(
        result["short_term_reversal"],
        0.50 * result["_return_5d_z"].abs() + 0.25 * established_trend.abs(),
        0.0,
    )
    result["strategy_score"] = result["momentum_score_raw"] - result["reversal_penalty"]

    result = result.sort_values("_original_order", kind="mergesort")
    result = result.drop(
        columns=[
            "_original_order",
            "_return_5d_z",
            "_return_20d_z",
            "_return_60d_z",
        ]
    )
    return result
