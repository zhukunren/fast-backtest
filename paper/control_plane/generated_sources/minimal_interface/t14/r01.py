import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "stable_liquidity_medium_strength",
    "market": "A-share",
    "frequency": "daily",
    "description": "Select stocks with stable liquidity and medium-term strength while avoiding short-term overheating.",
    "required_columns": ["trade_date", "close", "volume"],
    "optional_columns": ["stock_code", "ts_code", "symbol", "amount"],
    "output_column": "signal",
    "lookback_days": 60,
}


def trade_function(df):
    result = df.copy()
    required = {"trade_date", "close", "volume"}
    missing = required.difference(result.columns)
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(sorted(missing)))

    code_column = next(
        (column for column in ("stock_code", "ts_code", "symbol") if column in result.columns),
        None,
    )
    if code_column is None:
        code_column = "_strategy_code"
        result[code_column] = "single_asset"

    result["_original_order"] = np.arange(len(result))
    result["trade_date"] = pd.to_datetime(result["trade_date"])
    result = result.sort_values([code_column, "trade_date"], kind="mergesort")

    close = pd.to_numeric(result["close"], errors="coerce")
    volume = pd.to_numeric(result["volume"], errors="coerce")
    if "amount" in result.columns:
        liquidity = pd.to_numeric(result["amount"], errors="coerce")
    else:
        liquidity = close * volume

    grouped_close = close.groupby(result[code_column], sort=False)
    grouped_liquidity = liquidity.groupby(result[code_column], sort=False)

    result["medium_return"] = grouped_close.transform(
        lambda values: values.shift(5).div(values.shift(60)).sub(1.0)
    )
    result["short_return"] = grouped_close.transform(
        lambda values: values.div(values.shift(5)).sub(1.0)
    )
    result["liquidity_mean_20"] = grouped_liquidity.transform(
        lambda values: values.shift(1).rolling(20, min_periods=15).mean()
    )
    liquidity_std = grouped_liquidity.transform(
        lambda values: values.shift(1).rolling(20, min_periods=15).std(ddof=0)
    )
    result["liquidity_cv_20"] = liquidity_std.div(
        result["liquidity_mean_20"].replace(0, np.nan)
    )

    daily_group = result.groupby("trade_date", sort=False)
    result["liquidity_rank"] = daily_group["liquidity_mean_20"].rank(
        pct=True, method="average"
    )
    result["medium_strength_rank"] = daily_group["medium_return"].rank(
        pct=True, method="average"
    )
    result["liquidity_stability_rank"] = daily_group["liquidity_cv_20"].rank(
        pct=True, method="average", ascending=True
    )

    liquid_and_stable = (
        (result["liquidity_rank"] >= 0.40)
        & (result["liquidity_stability_rank"] >= 0.35)
    )
    medium_strong = (
        (result["medium_return"] > 0)
        & (result["medium_strength_rank"] >= 0.70)
    )
    not_overheated = result["short_return"].between(-0.08, 0.12, inclusive="both")
    valid = result[
        [
            "medium_return",
            "short_return",
            "liquidity_mean_20",
            "liquidity_cv_20",
        ]
    ].notna().all(axis=1)

    result["signal"] = (
        valid & liquid_and_stable & medium_strong & not_overheated
    ).astype("int8")
    result["strategy_score"] = (
        0.55 * result["medium_strength_rank"]
        + 0.25 * result["liquidity_rank"]
        + 0.20 * result["liquidity_stability_rank"]
    ).where(result["signal"].eq(1))

    result = result.sort_values("_original_order", kind="mergesort")
    result = result.drop(columns=["_original_order"])
    if code_column == "_strategy_code":
        result = result.drop(columns=[code_column])
    return result
