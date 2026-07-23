import pandas as pd


STRATEGY_META = {
    "name": "price_volume_momentum",
    "description": "价升量增动量策略，并过滤成交额过低的股票。",
    "frequency": "daily",
    "market": "A-share",
    "required_columns": ["close", "volume", "amount"],
    "signal_column": "signal",
    "parameters": {
        "momentum_window": 20,
        "volume_window": 5,
        "amount_window": 20,
        "min_amount": 50000000.0,
    },
}


def trade_function(df):
    """Return a copy of df with a deterministic long-entry signal column."""
    required = {"close", "volume", "amount"}
    missing = sorted(required.difference(df.columns), key=str.casefold)
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(missing))

    result = df.copy()
    original_index = result.index

    if "trade_date" in result.columns:
        result = result.sort_values("trade_date", kind="mergesort")

    close = pd.to_numeric(result["close"], errors="coerce")
    volume = pd.to_numeric(result["volume"], errors="coerce")
    amount = pd.to_numeric(result["amount"], errors="coerce")

    momentum_window = STRATEGY_META["parameters"]["momentum_window"]
    volume_window = STRATEGY_META["parameters"]["volume_window"]
    amount_window = STRATEGY_META["parameters"]["amount_window"]
    min_amount = STRATEGY_META["parameters"]["min_amount"]

    price_momentum = close.pct_change(momentum_window)
    recent_volume = volume.rolling(volume_window, min_periods=volume_window).mean()
    prior_volume = recent_volume.shift(volume_window)
    average_amount = amount.rolling(amount_window, min_periods=amount_window).mean()

    price_rising = price_momentum > 0
    volume_expanding = recent_volume > prior_volume
    liquid_enough = average_amount >= min_amount

    result["signal"] = (
        price_rising & volume_expanding & liquid_enough
    ).fillna(False).astype("int8")

    return result.reindex(original_index)
