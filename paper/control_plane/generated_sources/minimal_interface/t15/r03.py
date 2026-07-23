import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "ema_price_position_confirm",
    "market": "A-share",
    "frequency": "daily",
    "description": "指数平滑均线趋势与区间价格位置交叉确认，使用连续多日确认抑制单日噪声。",
    "required_columns": ["trade_date", "close"],
    "parameters": {
        "fast_span": 12,
        "slow_span": 26,
        "position_window": 20,
        "confirmation_days": 3,
        "entry_position": 0.60,
        "exit_position": 0.40
    },
    "signal_column": "signal",
    "signal_values": {"buy": 1, "hold": 0, "sell": -1}
}


def trade_function(df):
    """Calculate confirmed EMA and price-position trading signals."""
    required = {"trade_date", "close"}
    missing = required.difference(df.columns)
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(sorted(missing)))

    result = df.copy()
    result["_original_order"] = np.arange(len(result))
    result = result.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    close = pd.to_numeric(result["close"], errors="coerce")
    fast_span = STRATEGY_META["parameters"]["fast_span"]
    slow_span = STRATEGY_META["parameters"]["slow_span"]
    position_window = STRATEGY_META["parameters"]["position_window"]
    confirmation_days = STRATEGY_META["parameters"]["confirmation_days"]
    entry_position = STRATEGY_META["parameters"]["entry_position"]
    exit_position = STRATEGY_META["parameters"]["exit_position"]

    result["ema_fast"] = close.ewm(
        span=fast_span, adjust=False, min_periods=fast_span
    ).mean()
    result["ema_slow"] = close.ewm(
        span=slow_span, adjust=False, min_periods=slow_span
    ).mean()

    rolling_low = close.rolling(position_window, min_periods=position_window).min()
    rolling_high = close.rolling(position_window, min_periods=position_window).max()
    price_range = rolling_high - rolling_low
    result["price_position"] = ((close - rolling_low) / price_range.replace(0, np.nan)).clip(0, 1)
    result.loc[price_range.eq(0), "price_position"] = 0.5

    bullish = (
        result["ema_fast"].gt(result["ema_slow"])
        & close.gt(result["ema_fast"])
        & result["price_position"].ge(entry_position)
    )
    bearish = (
        result["ema_fast"].lt(result["ema_slow"])
        & close.lt(result["ema_fast"])
        & result["price_position"].le(exit_position)
    )

    bullish_confirmed = bullish.rolling(
        confirmation_days, min_periods=confirmation_days
    ).sum().eq(confirmation_days)
    bearish_confirmed = bearish.rolling(
        confirmation_days, min_periods=confirmation_days
    ).sum().eq(confirmation_days)

    buy_signal = bullish_confirmed & ~bullish_confirmed.shift(1, fill_value=False)
    sell_signal = bearish_confirmed & ~bearish_confirmed.shift(1, fill_value=False)

    result["signal"] = np.select(
        [buy_signal, sell_signal],
        [1, -1],
        default=0
    ).astype("int8")

    invalid = close.isna() | result["ema_slow"].isna() | result["price_position"].isna()
    result.loc[invalid, "signal"] = 0

    result = result.sort_values("_original_order", kind="mergesort")
    return result.drop(columns="_original_order").reset_index(drop=True)
