import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "volume_shock_stabilization_recovery",
    "market": "A-share",
    "frequency": "daily",
    "direction": "long_only",
    "event": "high-volume long bearish candle followed by low-volume stabilization and price recovery",
    "required_columns": ["trade_date", "open", "high", "low", "close", "volume"],
    "signal_columns": ["signal", "entry_signal", "exit_signal"],
    "parameters": {
        "volume_window": 20,
        "trend_window": 20,
        "shock_lookback": 8,
        "max_holding_days": 10,
        "volume_expansion_ratio": 1.8,
        "bearish_body_threshold": 0.04,
        "stabilization_volume_ratio": 0.75,
        "recovery_buffer": 0.005,
        "stop_loss": 0.06,
        "take_profit": 0.12,
    },
}


def trade_function(df):
    required = {"trade_date", "open", "high", "low", "close", "volume"}
    missing = sorted(required.difference(df.columns), key=str.casefold)
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(missing))

    out = df.copy()
    out["_original_order"] = np.arange(len(out))
    out = out.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    numeric_columns = ["open", "high", "low", "close", "volume"]
    for column in numeric_columns:
        out[column] = pd.to_numeric(out[column], errors="coerce")

    open_price = out["open"]
    high = out["high"]
    low = out["low"]
    close = out["close"]
    volume = out["volume"]

    prior_close = close.shift(1)
    prior_volume_mean = volume.shift(1).rolling(20, min_periods=10).mean()
    prior_close_mean = close.shift(1).rolling(20, min_periods=10).mean()

    candle_body = (open_price - close) / open_price.replace(0, np.nan)
    daily_return = close / prior_close.replace(0, np.nan) - 1.0
    expanded_volume = volume >= prior_volume_mean * 1.8
    long_bearish_candle = (close < open_price) & (candle_body >= 0.04) & (daily_return <= -0.03)
    below_recent_trend = close < prior_close_mean
    shock_event = expanded_volume & long_bearish_candle & below_recent_trend

    shock_close = close.where(shock_event).ffill()
    shock_open = open_price.where(shock_event).ffill()
    shock_low = low.where(shock_event).ffill()
    shock_volume = volume.where(shock_event).ffill()

    index_values = pd.Series(np.arange(len(out), dtype=float), index=out.index)
    shock_index = index_values.where(shock_event).ffill()
    days_since_shock = index_values - shock_index
    active_event = days_since_shock.between(1, 8)

    narrow_range = ((high - low) / prior_close.replace(0, np.nan)) <= 0.035
    holds_shock_low = low >= shock_low * 0.98
    contracted_volume = volume <= shock_volume * 0.75
    non_accelerating_decline = close >= prior_close * 0.98
    stabilization_day = active_event & contracted_volume & narrow_range & holds_shock_low & non_accelerating_decline

    stabilized_after_shock = stabilization_day.groupby(shock_index, dropna=False).cummax().fillna(False)
    recovery_level = np.maximum(shock_close, shock_open * 0.5 + shock_close * 0.5)
    crossed_recovery_level = (close >= recovery_level * 1.005) & (prior_close < recovery_level.shift(1) * 1.005)
    healthy_recovery_volume = volume <= shock_volume * 1.5
    raw_entry = active_event & stabilized_after_shock & crossed_recovery_level & healthy_recovery_volume

    entry_signal = pd.Series(False, index=out.index)
    exit_signal = pd.Series(False, index=out.index)
    signal = pd.Series(0, index=out.index, dtype="int8")

    in_position = False
    entry_price = np.nan
    holding_days = 0

    for i in range(len(out)):
        current_close = close.iat[i]
        if not in_position:
            if bool(raw_entry.iat[i]) and np.isfinite(current_close):
                entry_signal.iat[i] = True
                signal.iat[i] = 1
                in_position = True
                entry_price = current_close
                holding_days = 0
        else:
            holding_days += 1
            valid_price = np.isfinite(current_close) and np.isfinite(entry_price) and entry_price > 0
            return_since_entry = current_close / entry_price - 1.0 if valid_price else np.nan
            event_failed = np.isfinite(shock_low.iat[i]) and current_close < shock_low.iat[i] * 0.98
            stop_hit = valid_price and return_since_entry <= -0.06
            target_hit = valid_price and return_since_entry >= 0.12
            time_exit = holding_days >= 10
            if event_failed or stop_hit or target_hit or time_exit:
                exit_signal.iat[i] = True
                signal.iat[i] = -1
                in_position = False
                entry_price = np.nan
                holding_days = 0

    out["signal"] = signal
    out["entry_signal"] = entry_signal
    out["exit_signal"] = exit_signal
    out["shock_event"] = shock_event.fillna(False)
    out["stabilization_event"] = stabilization_day.fillna(False)
    out["recovery_event"] = raw_entry.fillna(False)

    out = out.sort_values("_original_order", kind="mergesort").drop(columns=["_original_order"])
    return out
