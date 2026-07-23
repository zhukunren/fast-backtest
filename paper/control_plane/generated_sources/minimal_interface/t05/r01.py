import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "medium_trend_low_volatility",
    "market": "A-share",
    "frequency": "daily",
    "description": "Select stocks in a medium-term uptrend with relatively low recent volatility and exit when the trend weakens.",
    "required_columns": ["trade_date", "close"],
    "optional_security_columns": ["ts_code", "stock_code", "code", "symbol"],
    "parameters": {
        "fast_window": 20,
        "slow_window": 60,
        "volatility_window": 20,
        "slope_lookback": 5,
        "low_volatility_quantile": 0.30,
    },
    "signal_columns": {
        "signal": "1 for entry, -1 for exit, and 0 otherwise",
        "position": "Desired end-of-day research position state",
    },
}


def trade_function(df):
    if not isinstance(df, pd.DataFrame):
        raise TypeError("df must be a pandas DataFrame")

    required = {"trade_date", "close"}
    missing = required.difference(df.columns)
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(sorted(missing)))

    data = df.copy()
    data["_input_order"] = np.arange(len(data))
    data["trade_date"] = pd.to_datetime(data["trade_date"], errors="coerce")
    data["close"] = pd.to_numeric(data["close"], errors="coerce")

    security_col = next(
        (col for col in ("ts_code", "stock_code", "code", "symbol") if col in data.columns),
        None,
    )
    if security_col is None:
        security_col = "_security_id"
        data[security_col] = "single_security"

    data = data.sort_values(
        [security_col, "trade_date", "_input_order"],
        kind="mergesort",
    ).reset_index(drop=True)

    grouped_close = data.groupby(security_col, sort=False)["close"]
    data["return_1d"] = grouped_close.pct_change(fill_method=None)
    data["ma_fast"] = grouped_close.transform(
        lambda values: values.rolling(20, min_periods=20).mean()
    )
    data["ma_slow"] = grouped_close.transform(
        lambda values: values.rolling(60, min_periods=60).mean()
    )
    data["volatility_20d"] = data.groupby(security_col, sort=False)[
        "return_1d"
    ].transform(lambda values: values.rolling(20, min_periods=20).std(ddof=0))
    data["ma_fast_5d_ago"] = data.groupby(security_col, sort=False)[
        "ma_fast"
    ].shift(5)

    data["trend_up"] = (
        (data["close"] > data["ma_fast"])
        & (data["ma_fast"] > data["ma_slow"])
        & (data["ma_fast"] > data["ma_fast_5d_ago"])
    )

    if df[security_col].nunique(dropna=False) > 1 if security_col in df.columns else False:
        data["volatility_rank"] = data.groupby("trade_date", sort=False)[
            "volatility_20d"
        ].rank(method="first", pct=True, ascending=True)
        data["low_volatility"] = data["volatility_rank"] <= 0.30
    else:
        data["volatility_rank"] = np.nan
        rolling_reference = data.groupby(security_col, sort=False)[
            "volatility_20d"
        ].transform(lambda values: values.rolling(60, min_periods=20).median())
        data["low_volatility"] = data["volatility_20d"] <= rolling_reference

    data["entry_condition"] = (
        data["trend_up"]
        & data["low_volatility"]
        & data["close"].notna()
        & data["volatility_20d"].notna()
    )
    data["exit_condition"] = (
        (data["close"] < data["ma_fast"])
        | (data["ma_fast"] <= data["ma_fast_5d_ago"])
        | (data["ma_fast"] < data["ma_slow"])
    ).fillna(False)

    position = np.zeros(len(data), dtype=np.int8)
    signal = np.zeros(len(data), dtype=np.int8)

    for _, indices in data.groupby(security_col, sort=False).groups.items():
        held = False
        for index in indices:
            if held and bool(data.at[index, "exit_condition"]):
                held = False
                signal[index] = -1
            elif not held and bool(data.at[index, "entry_condition"]):
                held = True
                signal[index] = 1
            position[index] = int(held)

    data["signal"] = signal
    data["position"] = position
    data = data.sort_values("_input_order", kind="mergesort")

    drop_columns = ["_input_order", "ma_fast_5d_ago"]
    if security_col == "_security_id":
        drop_columns.append(security_col)
    return data.drop(columns=drop_columns).reset_index(drop=True)
