import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "near_high_mild_pullback_restrength",
    "display_name": "阶段新高附近温和回调再走强",
    "market": "A-share",
    "frequency": "daily",
    "description": "选择接近阶段新高、近期完成温和回调并重新走强的股票。",
    "required_columns": ["trade_date", "open", "high", "low", "close", "volume"],
    "parameters": {
        "high_window": 60,
        "pullback_window": 10,
        "near_high_ratio": 0.92,
        "min_pullback": 0.03,
        "max_pullback": 0.12,
        "fast_ma": 5,
        "trend_ma": 20,
        "volume_window": 20,
        "stop_loss": 0.08,
        "max_holding_days": 20,
    },
    "signal_definition": {"buy": 1, "hold": 0, "sell": -1},
}


def _process_symbol(frame):
    p = STRATEGY_META["parameters"]
    frame = frame.sort_values("trade_date", kind="mergesort").copy()

    close = pd.to_numeric(frame["close"], errors="coerce")
    high = pd.to_numeric(frame["high"], errors="coerce")
    low = pd.to_numeric(frame["low"], errors="coerce")
    volume = pd.to_numeric(frame["volume"], errors="coerce")

    prior_stage_high = high.shift(1).rolling(
        p["high_window"], min_periods=p["high_window"]
    ).max()
    recent_peak = high.shift(1).rolling(
        p["pullback_window"], min_periods=p["pullback_window"]
    ).max()
    recent_trough = low.shift(1).rolling(
        p["pullback_window"], min_periods=p["pullback_window"]
    ).min()
    pullback_depth = 1.0 - recent_trough / recent_peak.replace(0, np.nan)

    ma_fast = close.rolling(p["fast_ma"], min_periods=p["fast_ma"]).mean()
    ma_trend = close.rolling(p["trend_ma"], min_periods=p["trend_ma"]).mean()
    avg_volume = volume.shift(1).rolling(
        p["volume_window"], min_periods=p["volume_window"]
    ).mean()

    near_stage_high = close >= prior_stage_high * p["near_high_ratio"]
    mild_pullback = pullback_depth.between(
        p["min_pullback"], p["max_pullback"], inclusive="both"
    )
    trend_intact = ma_trend > ma_trend.shift(5)
    crosses_fast_ma = (close > ma_fast) & (close.shift(1) <= ma_fast.shift(1))
    price_strength = close > high.shift(1)
    volume_confirmed = (volume >= avg_volume) & (volume <= avg_volume * 2.5)
    liquid_bar = (volume > 0) & (close > 0)

    setup = (
        near_stage_high
        & mild_pullback
        & trend_intact
        & crosses_fast_ma
        & price_strength
        & volume_confirmed
        & liquid_bar
    ).fillna(False)

    signal = pd.Series(0, index=frame.index, dtype="int8")
    position = pd.Series(0, index=frame.index, dtype="int8")
    entry_price = np.nan
    holding_days = 0
    in_position = False

    for i in range(len(frame)):
        idx = frame.index[i]
        current_close = close.iloc[i]
        if not np.isfinite(current_close):
            position.loc[idx] = int(in_position)
            continue

        if not in_position:
            if bool(setup.iloc[i]):
                signal.loc[idx] = 1
                in_position = True
                entry_price = current_close
                holding_days = 0
        else:
            holding_days += 1
            stop_hit = current_close <= entry_price * (1.0 - p["stop_loss"])
            trend_broken = (
                pd.notna(ma_trend.iloc[i])
                and current_close < ma_trend.iloc[i]
                and close.iloc[i - 1] >= ma_trend.iloc[i - 1]
            ) if i > 0 else False
            time_exit = holding_days >= p["max_holding_days"]
            if stop_hit or trend_broken or time_exit:
                signal.loc[idx] = -1
                in_position = False
                entry_price = np.nan
                holding_days = 0

        position.loc[idx] = int(in_position)

    frame["stage_high"] = prior_stage_high
    frame["pullback_depth"] = pullback_depth
    frame["ma_fast"] = ma_fast
    frame["ma_trend"] = ma_trend
    frame["buy_setup"] = setup.astype("int8")
    frame["signal"] = signal
    frame["position"] = position
    return frame


def trade_function(df):
    if not isinstance(df, pd.DataFrame):
        raise TypeError("df must be a pandas DataFrame")

    required = set(STRATEGY_META["required_columns"])
    missing = sorted(required.difference(df.columns), key=str.casefold)
    if missing:
        raise ValueError("missing required columns: " + ", ".join(missing))

    result = df.copy()
    result["trade_date"] = pd.to_datetime(result["trade_date"], errors="coerce")
    if result["trade_date"].isna().any():
        raise ValueError("trade_date contains invalid values")

    symbol_column = next(
        (name for name in ("stock_code", "ts_code", "symbol", "code") if name in result.columns),
        None,
    )
    if symbol_column is None:
        return _process_symbol(result).reset_index(drop=True)

    result = result.sort_values(
        [symbol_column, "trade_date"], kind="mergesort"
    )
    parts = [
        _process_symbol(group)
        for _, group in result.groupby(symbol_column, sort=True, dropna=False)
    ]
    return pd.concat(parts, axis=0).reset_index(drop=True)
