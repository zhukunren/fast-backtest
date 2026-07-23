import pandas as pd


STRATEGY_META = {
    "name": "price_volume_momentum",
    "description": "A-share daily momentum strategy requiring both price and volume to rise while filtering out low-turnover stocks.",
    "frequency": "daily",
    "required_columns": ["trade_date", "close", "volume", "amount"],
    "parameters": {
        "momentum_window": 5,
        "minimum_amount": 20000000.0,
    },
}


def trade_function(df):
    """Return a boolean signal aligned with the input dataframe index."""
    required_columns = {"trade_date", "close", "volume", "amount"}
    missing_columns = required_columns.difference(df.columns)
    if missing_columns:
        missing = ", ".join(sorted(missing_columns, key=str.casefold))
        raise ValueError(f"Missing required columns: {missing}")

    if df.empty:
        return pd.Series(False, index=df.index, dtype=bool, name="signal")

    work = df.loc[:, ["trade_date", "close", "volume", "amount"]].copy()
    work["_original_position"] = range(len(work))
    work = work.sort_values(
        ["trade_date", "_original_position"], kind="mergesort"
    )

    close = pd.to_numeric(work["close"], errors="coerce")
    volume = pd.to_numeric(work["volume"], errors="coerce")
    amount = pd.to_numeric(work["amount"], errors="coerce")

    momentum_window = STRATEGY_META["parameters"]["momentum_window"]
    minimum_amount = STRATEGY_META["parameters"]["minimum_amount"]

    price_momentum = close > close.shift(momentum_window)
    daily_price_rise = close > close.shift(1)
    volume_expansion = volume > volume.shift(1)
    sufficient_liquidity = amount >= minimum_amount
    valid_trading_data = (close > 0) & (volume > 0) & amount.notna()

    work["_signal"] = (
        price_momentum
        & daily_price_rise
        & volume_expansion
        & sufficient_liquidity
        & valid_trading_data
    ).fillna(False)

    work = work.sort_values("_original_position", kind="mergesort")
    return pd.Series(
        work["_signal"].to_numpy(dtype=bool),
        index=df.index,
        dtype=bool,
        name="signal",
    )
