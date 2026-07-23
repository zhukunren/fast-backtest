import pandas as pd


STRATEGY_META = {
    "name": "price_volume_momentum",
    "market": "A-share",
    "frequency": "daily",
    "description": "Select stocks with rising prices, expanding volume, positive momentum, and sufficient turnover.",
    "required_columns": [
        "trade_date",
        "close",
        "volume",
        "amount",
    ],
    "parameters": {
        "momentum_window": 20,
        "volume_window": 5,
        "amount_window": 20,
        "min_average_amount": 50000000.0,
    },
    "signal_column": "signal",
}


def trade_function(df):
    """Return the input observations with a deterministic long-entry signal."""
    required = set(STRATEGY_META["required_columns"])
    missing = sorted(required.difference(df.columns), key=str.casefold)
    if missing:
        raise ValueError(f"Missing required columns: {missing}")

    result = df.copy()
    original_index_name = result.index.name
    result["_input_order"] = range(len(result))

    symbol_candidates = ("symbol", "stock_code", "ts_code", "code")
    symbol_column = next(
        (column for column in symbol_candidates if column in result.columns),
        None,
    )

    sort_columns = ["trade_date"]
    if symbol_column is not None:
        sort_columns = [symbol_column, "trade_date"]
    result = result.sort_values(sort_columns, kind="mergesort").copy()

    momentum_window = STRATEGY_META["parameters"]["momentum_window"]
    volume_window = STRATEGY_META["parameters"]["volume_window"]
    amount_window = STRATEGY_META["parameters"]["amount_window"]
    min_average_amount = STRATEGY_META["parameters"]["min_average_amount"]

    def calculate_signal(group):
        group = group.copy()
        close = pd.to_numeric(group["close"], errors="coerce")
        volume = pd.to_numeric(group["volume"], errors="coerce")
        amount = pd.to_numeric(group["amount"], errors="coerce")

        price_rising = close > close.shift(1)
        volume_rising = volume > volume.shift(1)
        momentum = close.pct_change(momentum_window, fill_method=None)
        average_volume = volume.shift(1).rolling(
            volume_window,
            min_periods=volume_window,
        ).mean()
        average_amount = amount.rolling(
            amount_window,
            min_periods=amount_window,
        ).mean()

        volume_expansion = volume > average_volume
        liquid_enough = average_amount >= min_average_amount
        valid_data = close.notna() & volume.notna() & amount.notna()

        group["signal"] = (
            valid_data
            & price_rising
            & volume_rising
            & volume_expansion
            & momentum.gt(0)
            & liquid_enough
        ).astype("int8")
        return group

    if symbol_column is None:
        result = calculate_signal(result)
    else:
        result = (
            result.groupby(symbol_column, sort=False, group_keys=False)
            .apply(calculate_signal, include_groups=True)
        )

    result = result.sort_values("_input_order", kind="mergesort")
    result = result.drop(columns="_input_order")
    result.index.name = original_index_name
    return result
