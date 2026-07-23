import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "near_high_mild_pullback_restrength",
    "market": "A-share",
    "frequency": "daily",
    "description": "选择接近阶段新高、刚完成温和回调并重新走强的股票。",
    "required_columns": ["trade_date", "close", "high", "low"],
    "signal_column": "buy_signal",
    "parameters": {
        "stage_high_window": 60,
        "near_high_ratio": 0.90,
        "pullback_window": 10,
        "pullback_min": 0.02,
        "pullback_max": 0.10,
        "breakout_window": 5,
        "trend_window": 20,
        "volume_window": 20,
        "volume_ratio": 1.05,
    },
}


def trade_function(df):
    """Return a copy of df with a boolean buy_signal column."""
    required = {"trade_date", "close", "high", "low"}
    missing = sorted(required.difference(df.columns), key=str.casefold)
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(missing))

    result = df.copy()
    result["_input_order"] = np.arange(len(result))
    result["trade_date"] = pd.to_datetime(result["trade_date"], errors="coerce")

    symbol_column = next(
        (column for column in ("stock_code", "ts_code", "symbol", "code") if column in result.columns),
        None,
    )
    sort_columns = ([symbol_column] if symbol_column else []) + ["trade_date", "_input_order"]
    result = result.sort_values(sort_columns, kind="mergesort")

    for column in ("close", "high", "low", "volume"):
        if column in result.columns:
            result[column] = pd.to_numeric(result[column], errors="coerce")

    groups = result.groupby(symbol_column, sort=False, group_keys=False) if symbol_column else [(None, result)]
    pieces = []

    for _, group in groups:
        group = group.copy()
        close = group["close"]
        high = group["high"]
        low = group["low"]

        prior_stage_high = high.shift(1).rolling(60, min_periods=40).max()
        recent_peak = high.shift(1).rolling(10, min_periods=5).max()
        recent_low = low.shift(1).rolling(10, min_periods=5).min()
        prior_short_high = high.shift(1).rolling(5, min_periods=3).max()
        ma20 = close.shift(1).rolling(20, min_periods=15).mean()
        previous_close = close.shift(1)

        near_stage_high = close >= prior_stage_high * 0.90
        pullback_depth = 1.0 - recent_low / recent_peak.replace(0, np.nan)
        mild_pullback = pullback_depth.between(0.02, 0.10, inclusive="both")
        stayed_controlled = recent_low >= prior_stage_high * 0.85
        renewed_strength = (
            (close > previous_close)
            & (close > prior_short_high)
            & (close > ma20)
            & (close >= high * 0.98)
        )

        if "volume" in group.columns:
            prior_volume_mean = group["volume"].shift(1).rolling(20, min_periods=10).mean()
            volume_confirmation = group["volume"] >= prior_volume_mean * 1.05
        else:
            volume_confirmation = pd.Series(True, index=group.index)

        valid_price = (close > 0) & (high >= low) & close.notna()
        group["buy_signal"] = (
            valid_price
            & near_stage_high
            & mild_pullback
            & stayed_controlled
            & renewed_strength
            & volume_confirmation
        ).fillna(False).astype(bool)
        pieces.append(group)

    result = pd.concat(pieces, axis=0) if pieces else result.assign(buy_signal=False)
    result = result.sort_values("_input_order", kind="mergesort").drop(columns=["_input_order"])
    return result
