import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "medium_trend_low_volatility",
    "version": "1.0.0",
    "frequency": "daily",
    "market": "A_share",
    "description": "Select relatively low-volatility stocks in established medium-term uptrends and exit when trend strength deteriorates.",
    "required_columns": ["trade_date", "close"],
    "parameters": {
        "fast_window": 20,
        "slow_window": 60,
        "volatility_window": 20,
        "momentum_window": 20,
        "low_volatility_quantile": 0.4,
    },
    "signal_columns": {
        "signal": "1 for entry, -1 for exit, 0 otherwise",
        "position": "long-only position state after executing the daily signal",
    },
}


def trade_function(df):
    """Generate long-only daily signals without using future information."""
    required = {"trade_date", "close"}
    missing = sorted(required.difference(df.columns), key=str.casefold)
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(missing))

    out = df.copy()
    out["trade_date"] = pd.to_datetime(out["trade_date"], errors="raise")

    symbol_candidates = ("ts_code", "symbol", "stock_code", "code")
    symbol_col = next((column for column in symbol_candidates if column in out.columns), None)
    if symbol_col is None:
        symbol_col = "_strategy_symbol"
        out[symbol_col] = "__single_asset__"

    out["_strategy_row_order"] = np.arange(len(out))
    out = out.sort_values([symbol_col, "trade_date"], kind="mergesort").reset_index(drop=True)
    out["close"] = pd.to_numeric(out["close"], errors="coerce")

    grouped_close = out.groupby(symbol_col, sort=False)["close"]
    out["ma_fast"] = grouped_close.transform(
        lambda values: values.rolling(20, min_periods=20).mean()
    )
    out["ma_slow"] = grouped_close.transform(
        lambda values: values.rolling(60, min_periods=60).mean()
    )
    out["momentum_20d"] = grouped_close.transform(
        lambda values: values.pct_change(20, fill_method=None)
    )

    out["daily_return"] = grouped_close.transform(
        lambda values: values.pct_change(fill_method=None)
    )
    out["volatility_20d"] = out.groupby(symbol_col, sort=False)["daily_return"].transform(
        lambda values: values.rolling(20, min_periods=20).std(ddof=0)
    )
    out["slow_ma_slope"] = out.groupby(symbol_col, sort=False)["ma_slow"].transform(
        lambda values: values.pct_change(5, fill_method=None)
    )

    out["volatility_percentile"] = out.groupby("trade_date", sort=False)[
        "volatility_20d"
    ].rank(method="average", pct=True)
    single_asset = out[symbol_col].nunique(dropna=False) == 1
    if single_asset:
        out["volatility_percentile"] = out.groupby(symbol_col, sort=False)[
            "volatility_20d"
        ].transform(
            lambda values: values.rolling(60, min_periods=20).rank(pct=True)
        )

    valid_price = out["close"].notna() & out["close"].gt(0)
    established_uptrend = (
        valid_price
        & out["ma_fast"].gt(out["ma_slow"])
        & out["close"].gt(out["ma_fast"])
        & out["slow_ma_slope"].gt(0)
        & out["momentum_20d"].gt(0)
    )
    low_volatility = out["volatility_percentile"].le(0.4)
    entry_condition = established_uptrend & low_volatility

    weakening_trend = (
        out["close"].lt(out["ma_fast"])
        | out["ma_fast"].lt(out["ma_slow"])
        | out["slow_ma_slope"].le(0)
        | out["momentum_20d"].le(0)
        | ~valid_price
    )

    signal = np.zeros(len(out), dtype=np.int8)
    position = np.zeros(len(out), dtype=np.int8)
    for indices in out.groupby(symbol_col, sort=False).indices.values():
        held = False
        for index in indices:
            if held and bool(weakening_trend.iloc[index]):
                signal[index] = -1
                held = False
            elif not held and bool(entry_condition.iloc[index]):
                signal[index] = 1
                held = True
            position[index] = int(held)

    out["signal"] = signal
    out["position"] = position
    out = out.sort_values("_strategy_row_order", kind="mergesort")
    out = out.drop(columns=["_strategy_row_order", "daily_return"])
    if symbol_col == "_strategy_symbol":
        out = out.drop(columns=[symbol_col])
    return out.reset_index(drop=True)
