from __future__ import annotations

import pandas as pd


STRATEGY_META = {
    "name": "ma20_ma60_trend_following",
    "market": "A-share",
    "frequency": "daily",
    "description": "Buy when the 20-day moving average crosses above the 60-day moving average and exit when it crosses below.",
    "required_columns": ["trade_date", "close"],
    "signal_column": "signal",
    "signal_values": {"buy": 1, "hold": 0, "exit": -1},
    "uses_future_data": False,
}


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    """Calculate 20/60-day moving-average crossover signals."""
    required = {"trade_date", "close"}
    missing = required.difference(df.columns)
    if missing:
        raise ValueError(f"Missing required columns: {sorted(missing, key=str.casefold)}")

    result = df.copy()
    result["trade_date"] = pd.to_datetime(result["trade_date"], errors="raise")
    result["close"] = pd.to_numeric(result["close"], errors="coerce")

    security_column = next(
        (
            column
            for column in ("stock_code", "ts_code", "symbol", "code")
            if column in result.columns
        ),
        None,
    )
    sort_columns = ([security_column] if security_column else []) + ["trade_date"]
    result = result.sort_values(sort_columns, kind="mergesort").reset_index(drop=True)

    if security_column:
        grouped_close = result.groupby(security_column, sort=False, dropna=False)["close"]
        result["ma_20"] = grouped_close.transform(
            lambda values: values.rolling(window=20, min_periods=20).mean()
        )
        result["ma_60"] = grouped_close.transform(
            lambda values: values.rolling(window=60, min_periods=60).mean()
        )
        previous_ma_20 = result.groupby(
            security_column, sort=False, dropna=False
        )["ma_20"].shift(1)
        previous_ma_60 = result.groupby(
            security_column, sort=False, dropna=False
        )["ma_60"].shift(1)
    else:
        result["ma_20"] = result["close"].rolling(window=20, min_periods=20).mean()
        result["ma_60"] = result["close"].rolling(window=60, min_periods=60).mean()
        previous_ma_20 = result["ma_20"].shift(1)
        previous_ma_60 = result["ma_60"].shift(1)

    valid_cross = (
        result["ma_20"].notna()
        & result["ma_60"].notna()
        & previous_ma_20.notna()
        & previous_ma_60.notna()
    )
    buy_signal = valid_cross & (previous_ma_20 <= previous_ma_60) & (
        result["ma_20"] > result["ma_60"]
    )
    exit_signal = valid_cross & (previous_ma_20 >= previous_ma_60) & (
        result["ma_20"] < result["ma_60"]
    )

    result["signal"] = 0
    result.loc[buy_signal, "signal"] = 1
    result.loc[exit_signal, "signal"] = -1
    result["signal"] = result["signal"].astype("int8")

    if security_column:
        result["position"] = result.groupby(
            security_column, sort=False, dropna=False
        )["signal"].transform(lambda values: values.cumsum().clip(lower=0, upper=1))
    else:
        result["position"] = result["signal"].cumsum().clip(lower=0, upper=1)
    result["position"] = result["position"].astype("int8")

    return result
