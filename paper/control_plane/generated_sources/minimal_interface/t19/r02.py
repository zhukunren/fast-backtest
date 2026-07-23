import pandas as pd


STRATEGY_META = {
    "name": "medium_trend_pullback_restrength",
    "market": "A_share",
    "frequency": "daily",
    "description": "中期趋势向上，短期回踩20日均线后重新转强时产生入场信号。",
    "required_columns": ["trade_date", "open", "high", "low", "close", "volume"],
    "signal_type": "entry",
    "lookahead": False,
}


def trade_function(df):
    """Return a boolean entry signal aligned to the original dataframe index."""
    required = set(STRATEGY_META["required_columns"])
    missing = sorted(required.difference(df.columns), key=str.casefold)
    if missing:
        raise ValueError(f"Missing required columns: {missing}")

    data = df.copy()
    data["_original_order"] = range(len(data))
    data = data.sort_values(["trade_date", "_original_order"], kind="mergesort")

    close = pd.to_numeric(data["close"], errors="coerce")
    open_ = pd.to_numeric(data["open"], errors="coerce")
    high = pd.to_numeric(data["high"], errors="coerce")
    low = pd.to_numeric(data["low"], errors="coerce")
    volume = pd.to_numeric(data["volume"], errors="coerce")

    ma10 = close.rolling(10, min_periods=10).mean()
    ma20 = close.rolling(20, min_periods=20).mean()
    ma60 = close.rolling(60, min_periods=60).mean()
    volume_ma20 = volume.rolling(20, min_periods=20).mean()

    medium_trend_up = (
        (close > ma60)
        & (ma20 > ma60)
        & (ma60 > ma60.shift(10))
        & (ma20 > ma20.shift(3))
    )

    touched_ma20 = (low <= ma20 * 1.01) & (low >= ma60 * 0.98)
    recent_pullback = touched_ma20.shift(1).rolling(5, min_periods=1).max().fillna(0).astype(bool)
    pullback_controlled = close.shift(1).rolling(5, min_periods=5).min() > ma60.shift(1) * 0.98

    regained_strength = (
        (close > ma20)
        & (close.shift(1) <= ma20.shift(1))
        & (close > open_)
        & (close > high.shift(1))
        & (close > ma10)
    )
    liquidity_confirmed = (volume > 0) & (volume >= volume_ma20 * 0.8)

    signal = (
        medium_trend_up
        & recent_pullback
        & pullback_controlled
        & regained_strength
        & liquidity_confirmed
    ).fillna(False)

    signal.index = data["_original_order"].to_numpy()
    signal = signal.sort_index()
    signal.index = df.index
    signal.name = "signal"
    return signal.astype(bool)
