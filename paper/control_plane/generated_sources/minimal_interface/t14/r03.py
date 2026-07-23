import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "stable_liquidity_medium_strength",
    "market": "A-share",
    "frequency": "daily",
    "description": "Select stocks with stable liquidity, medium-term strength, and limited short-term overheating.",
    "required_columns": ["trade_date", "stock_code", "close"],
    "optional_columns": ["amount", "volume"],
    "parameters": {
        "liquidity_window": 20,
        "medium_window": 60,
        "short_window": 5,
        "minimum_history": 61,
        "minimum_liquidity_percentile": 0.30,
        "maximum_liquidity_cv_percentile": 0.70,
        "minimum_medium_return": 0.0,
        "maximum_short_return": 0.10,
        "maximum_ma20_extension": 0.08,
    },
    "output_columns": [
        "medium_return",
        "short_return",
        "liquidity_median_20d",
        "liquidity_cv_20d",
        "ma20_extension",
        "strategy_score",
        "signal",
    ],
}


def trade_function(df):
    required = {"trade_date", "stock_code", "close"}
    missing = sorted(required.difference(df.columns), key=str.casefold)
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(missing))

    data = df.copy()
    data["trade_date"] = pd.to_datetime(data["trade_date"])
    data = data.sort_values(
        ["stock_code", "trade_date"], kind="mergesort"
    ).reset_index(drop=True)

    close = pd.to_numeric(data["close"], errors="coerce")
    if "amount" in data.columns:
        liquidity = pd.to_numeric(data["amount"], errors="coerce")
    elif "volume" in data.columns:
        volume = pd.to_numeric(data["volume"], errors="coerce")
        liquidity = close * volume
    else:
        raise ValueError("Either amount or volume is required to measure liquidity")

    data["_close"] = close.where(close > 0)
    data["_liquidity"] = liquidity.where(liquidity > 0)
    grouped = data.groupby("stock_code", sort=False, group_keys=False)

    data["medium_return"] = grouped["_close"].pct_change(60, fill_method=None)
    data["short_return"] = grouped["_close"].pct_change(5, fill_method=None)
    data["_ma20"] = grouped["_close"].transform(
        lambda s: s.rolling(20, min_periods=20).mean()
    )
    data["ma20_extension"] = data["_close"] / data["_ma20"] - 1.0

    data["liquidity_median_20d"] = grouped["_liquidity"].transform(
        lambda s: s.rolling(20, min_periods=20).median()
    )
    liquidity_mean = grouped["_liquidity"].transform(
        lambda s: s.rolling(20, min_periods=20).mean()
    )
    liquidity_std = grouped["_liquidity"].transform(
        lambda s: s.rolling(20, min_periods=20).std(ddof=0)
    )
    data["liquidity_cv_20d"] = liquidity_std / liquidity_mean.replace(0, np.nan)
    data["_history"] = grouped.cumcount() + 1

    by_date = data.groupby("trade_date", sort=False)
    data["_liquidity_rank"] = by_date["liquidity_median_20d"].rank(
        pct=True, method="average"
    )
    data["_stability_rank"] = by_date["liquidity_cv_20d"].rank(
        pct=True, method="average", ascending=True
    )
    data["_medium_rank"] = by_date["medium_return"].rank(
        pct=True, method="average"
    )
    data["_short_heat_rank"] = by_date["short_return"].rank(
        pct=True, method="average"
    )

    eligible = (
        (data["_history"] >= 61)
        & (data["_liquidity_rank"] >= 0.30)
        & (data["_stability_rank"] <= 0.70)
        & (data["medium_return"] > 0.0)
        & (data["short_return"] <= 0.10)
        & (data["ma20_extension"] <= 0.08)
        & data["medium_return"].notna()
        & data["short_return"].notna()
        & data["liquidity_cv_20d"].notna()
    )

    stability_score = 1.0 - data["_stability_rank"]
    not_overheated_score = 1.0 - data["_short_heat_rank"]
    data["strategy_score"] = (
        0.55 * data["_medium_rank"]
        + 0.25 * stability_score
        + 0.20 * not_overheated_score
    ).where(eligible)
    data["signal"] = eligible.astype("int8")

    data = data.sort_values(
        ["trade_date", "signal", "strategy_score", "stock_code"],
        ascending=[True, False, False, True],
        kind="mergesort",
        na_position="last",
    )
    internal_columns = [column for column in data.columns if column.startswith("_")]
    return data.drop(columns=internal_columns).reset_index(drop=True)
