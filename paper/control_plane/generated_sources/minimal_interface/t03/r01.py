import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "short_term_oversold_reversal",
    "display_name": "短期超跌反转策略",
    "description": "连续下跌并出现止跌信号时买入，价格恢复至短期均线附近时卖出。",
    "frequency": "daily",
    "market": "A-share",
    "parameters": {
        "decline_days": 3,
        "short_ma_window": 5,
        "oversold_window": 10,
        "oversold_discount": 0.03,
        "recovery_tolerance": 0.01,
        "max_holding_days": 10,
    },
    "required_columns": ["close"],
    "signal_columns": ["buy_signal", "sell_signal", "signal", "position"],
}


def trade_function(df):
    """Generate long-only daily signals without using future information."""
    if not isinstance(df, pd.DataFrame):
        raise TypeError("df must be a pandas DataFrame")
    if "close" not in df.columns:
        raise ValueError("df must contain a 'close' column")

    result = df.copy()
    original_index_name = result.index.name
    result["__original_order"] = np.arange(len(result))

    if "trade_date" in result.columns:
        result = result.sort_values(
            ["trade_date", "__original_order"], kind="mergesort"
        ).reset_index(drop=True)
    else:
        result = result.reset_index(drop=True)

    close = pd.to_numeric(result["close"], errors="coerce")
    decline_days = int(STRATEGY_META["parameters"]["decline_days"])
    short_ma_window = int(STRATEGY_META["parameters"]["short_ma_window"])
    oversold_window = int(STRATEGY_META["parameters"]["oversold_window"])
    oversold_discount = float(STRATEGY_META["parameters"]["oversold_discount"])
    recovery_tolerance = float(
        STRATEGY_META["parameters"]["recovery_tolerance"]
    )
    max_holding_days = int(STRATEGY_META["parameters"]["max_holding_days"])

    daily_return = close.pct_change(fill_method=None)
    prior_declines = daily_return.shift(1).lt(0)
    consecutive_decline = prior_declines.rolling(
        decline_days, min_periods=decline_days
    ).sum().eq(decline_days)

    short_ma = close.rolling(short_ma_window, min_periods=short_ma_window).mean()
    oversold_ma = close.rolling(oversold_window, min_periods=oversold_window).mean()
    materially_oversold = close.shift(1).le(
        oversold_ma.shift(1) * (1.0 - oversold_discount)
    )

    stopped_falling = close.ge(close.shift(1))
    if {"open", "low"}.issubset(result.columns):
        open_price = pd.to_numeric(result["open"], errors="coerce")
        low = pd.to_numeric(result["low"], errors="coerce")
        body = (close - open_price).abs()
        lower_shadow = np.minimum(open_price, close) - low
        stopped_falling = stopped_falling | (
            close.gt(open_price) & lower_shadow.gt(body)
        )

    entry_setup = (
        consecutive_decline
        & materially_oversold
        & stopped_falling
        & close.notna()
    ).fillna(False)
    recovered_to_ma = close.ge(short_ma * (1.0 - recovery_tolerance)).fillna(False)

    buy_signal = np.zeros(len(result), dtype=bool)
    sell_signal = np.zeros(len(result), dtype=bool)
    position = np.zeros(len(result), dtype=np.int8)
    in_position = False
    holding_days = 0

    for i in range(len(result)):
        if not in_position:
            if bool(entry_setup.iloc[i]):
                buy_signal[i] = True
                in_position = True
                holding_days = 0
        else:
            holding_days += 1
            if bool(recovered_to_ma.iloc[i]) or holding_days >= max_holding_days:
                sell_signal[i] = True
                in_position = False
                holding_days = 0

        position[i] = 1 if in_position else 0

    result["short_ma"] = short_ma
    result["oversold_ma"] = oversold_ma
    result["buy_signal"] = buy_signal
    result["sell_signal"] = sell_signal
    result["signal"] = buy_signal.astype(np.int8) - sell_signal.astype(np.int8)
    result["position"] = position

    result = result.sort_values("__original_order", kind="mergesort")
    result = result.drop(columns="__original_order")
    result.index = df.index
    result.index.name = original_index_name
    return result
