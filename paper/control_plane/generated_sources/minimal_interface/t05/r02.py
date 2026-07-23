import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "medium_trend_low_volatility",
    "market": "A-share",
    "frequency": "daily",
    "description": "Enter medium-term uptrends with relatively low recent volatility and exit when the trend weakens.",
    "required_columns": ["trade_date", "close"],
    "parameters": {
        "fast_window": 20,
        "slow_window": 60,
        "slope_lookback": 10,
        "volatility_window": 20,
        "low_volatility_quantile": 0.30,
    },
    "signal_timing": "Signals use the previous completed daily bar.",
}


def trade_function(df):
    """Return a copy of df with indicators, event signals, and target position."""
    if not isinstance(df, pd.DataFrame):
        raise TypeError("df must be a pandas DataFrame")

    required = {"trade_date", "close"}
    missing = sorted(required.difference(df.columns), key=str.casefold)
    if missing:
        raise ValueError("missing required columns: " + ", ".join(missing))

    result = df.copy()
    result["_original_order"] = np.arange(len(result))
    result["trade_date"] = pd.to_datetime(result["trade_date"], errors="coerce")
    result["close"] = pd.to_numeric(result["close"], errors="coerce")

    symbol_candidates = ("stock_code", "symbol", "code", "ts_code")
    symbol_col = next((name for name in symbol_candidates if name in result.columns), None)
    if symbol_col is None:
        symbol_col = "_strategy_symbol"
        result[symbol_col] = "SINGLE_ASSET"

    result = result.sort_values(
        [symbol_col, "trade_date", "_original_order"],
        kind="mergesort",
        na_position="last",
    ).reset_index(drop=True)

    grouped_close = result.groupby(symbol_col, sort=False, dropna=False)["close"]
    result["return_1d"] = grouped_close.pct_change(fill_method=None)
    result["ma_20"] = grouped_close.transform(
        lambda values: values.rolling(20, min_periods=20).mean()
    )
    result["ma_60"] = grouped_close.transform(
        lambda values: values.rolling(60, min_periods=60).mean()
    )
    result["ma_60_prior"] = result.groupby(
        symbol_col, sort=False, dropna=False
    )["ma_60"].shift(10)
    result["volatility_20"] = result.groupby(
        symbol_col, sort=False, dropna=False
    )["return_1d"].transform(
        lambda values: values.rolling(20, min_periods=15).std(ddof=0)
    )

    medium_uptrend = (
        (result["close"] > result["ma_60"])
        & (result["ma_20"] > result["ma_60"])
        & (result["ma_60"] > result["ma_60_prior"])
    )
    trend_weak = (
        (result["close"] < result["ma_20"])
        | (result["ma_20"] <= result["ma_60"])
    )

    eligible_volatility = result["volatility_20"].where(medium_uptrend)
    result["volatility_rank"] = eligible_volatility.groupby(
        result["trade_date"], sort=False, dropna=False
    ).rank(method="first", pct=True, ascending=True)
    eligible_count = medium_uptrend.groupby(result["trade_date"], sort=False).transform("sum")
    selected = medium_uptrend & (
        (result["volatility_rank"] <= 0.30) | (eligible_count == 1)
    )

    result["entry_setup"] = selected.fillna(False)
    result["exit_setup"] = trend_weak.fillna(False)
    result["entry_signal"] = result.groupby(
        symbol_col, sort=False, dropna=False
    )["entry_setup"].shift(1, fill_value=False).astype(bool)
    result["exit_signal"] = result.groupby(
        symbol_col, sort=False, dropna=False
    )["exit_setup"].shift(1, fill_value=False).astype(bool)

    result["position"] = 0
    result["signal"] = 0
    for _, indices in result.groupby(symbol_col, sort=False, dropna=False).groups.items():
        holding = 0
        for index in indices:
            if holding and bool(result.at[index, "exit_signal"]):
                holding = 0
                result.at[index, "signal"] = -1
            elif not holding and bool(result.at[index, "entry_signal"]):
                holding = 1
                result.at[index, "signal"] = 1
            result.at[index, "position"] = holding

    result["buy_signal"] = result["signal"].eq(1)
    result["sell_signal"] = result["signal"].eq(-1)
    result = result.sort_values("_original_order", kind="mergesort").drop(
        columns=["_original_order"]
    )
    if symbol_col == "_strategy_symbol":
        result = result.drop(columns=[symbol_col])
    return result.reset_index(drop=True)
