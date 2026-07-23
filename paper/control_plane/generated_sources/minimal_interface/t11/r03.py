import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "volume_long_bear_reclaim_reversal",
    "market": "A-share",
    "frequency": "daily",
    "description": "识别放量长阴事件，在随后缩量企稳且收盘价重新站上长阴实体中点时触发反转信号。",
    "signal_column": "signal",
    "signal_values": {"buy": 1, "hold": 0, "sell": -1},
    "execution_assumption": "信号仅使用当日及此前数据生成，建议在下一交易日执行。",
    "parameters": {
        "event_return_max": -0.04,
        "event_body_min": 0.035,
        "event_volume_ratio_min": 1.8,
        "reclaim_window": 8,
        "contraction_ratio_max": 0.70,
        "stabilization_range_max": 0.045,
        "event_low_tolerance": 0.02,
        "stop_loss": 0.05,
        "take_profit": 0.10,
        "max_holding_days": 10
    }
}


def _find_column(columns, candidates):
    mapping = {str(column).casefold(): column for column in columns}
    for candidate in candidates:
        if candidate.casefold() in mapping:
            return mapping[candidate.casefold()]
    return None


def _calculate_group(group, open_col, high_col, low_col, close_col, volume_col):
    group = group.copy()
    open_price = pd.to_numeric(group[open_col], errors="coerce")
    high_price = pd.to_numeric(group[high_col], errors="coerce")
    low_price = pd.to_numeric(group[low_col], errors="coerce")
    close_price = pd.to_numeric(group[close_col], errors="coerce")
    volume = pd.to_numeric(group[volume_col], errors="coerce")

    previous_close = close_price.shift(1)
    daily_return = close_price.div(previous_close).sub(1.0)
    body_return = close_price.div(open_price).sub(1.0)
    body_ratio = open_price.sub(close_price).div(previous_close)
    average_volume = volume.shift(1).rolling(20, min_periods=5).mean()
    volume_ratio = volume.div(average_volume)

    long_bear_event = (
        (daily_return <= -0.04)
        & (body_return < 0.0)
        & (body_ratio >= 0.035)
        & (volume_ratio >= 1.8)
        & (volume > 0.0)
    ).fillna(False)

    signal = np.zeros(len(group), dtype=np.int8)
    event_age = np.full(len(group), np.nan)
    event_flag = long_bear_event.astype(np.int8).to_numpy()

    candidate = None
    in_position = False
    entry_price = np.nan
    holding_days = 0

    opens = open_price.to_numpy(dtype=float)
    highs = high_price.to_numpy(dtype=float)
    lows = low_price.to_numpy(dtype=float)
    closes = close_price.to_numpy(dtype=float)
    volumes = volume.to_numpy(dtype=float)

    for i in range(len(group)):
        if not all(np.isfinite(value) for value in (opens[i], highs[i], lows[i], closes[i], volumes[i])):
            continue

        if in_position:
            holding_days += 1
            stop_price = entry_price * 0.95
            target_price = entry_price * 1.10
            trend_failed = candidate is not None and closes[i] < candidate["event_midpoint"]
            if (
                lows[i] <= stop_price
                or highs[i] >= target_price
                or holding_days >= 10
                or trend_failed
            ):
                signal[i] = -1
                in_position = False
                entry_price = np.nan
                holding_days = 0
                candidate = None
                continue

        if event_flag[i] == 1:
            candidate = {
                "index": i,
                "event_low": lows[i],
                "event_volume": volumes[i],
                "event_midpoint": (opens[i] + closes[i]) / 2.0
            }
            continue

        if candidate is None or in_position:
            continue

        age = i - candidate["index"]
        event_age[i] = age
        if age > 8 or lows[i] < candidate["event_low"] * 0.98:
            candidate = None
            continue

        if age < 2:
            continue

        intraday_range = (highs[i] - lows[i]) / closes[i] if closes[i] > 0.0 else np.nan
        contracted_volume = volumes[i] <= candidate["event_volume"] * 0.70
        stabilized = lows[i] >= candidate["event_low"] * 0.98 and intraday_range <= 0.045
        previous_value = closes[i - 1] if i > 0 else np.nan
        reclaimed = (
            np.isfinite(previous_value)
            and previous_value <= candidate["event_midpoint"]
            and closes[i] > candidate["event_midpoint"]
        )

        if contracted_volume and stabilized and reclaimed:
            signal[i] = 1
            in_position = True
            entry_price = closes[i]
            holding_days = 0

    group["long_bear_event"] = event_flag
    group["event_age"] = event_age
    group["volume_ratio_20"] = volume_ratio
    group["signal"] = signal
    return group


def trade_function(df):
    if not isinstance(df, pd.DataFrame):
        raise TypeError("df must be a pandas DataFrame")

    result = df.copy()
    open_col = _find_column(result.columns, ("open", "开盘", "开盘价"))
    high_col = _find_column(result.columns, ("high", "最高", "最高价"))
    low_col = _find_column(result.columns, ("low", "最低", "最低价"))
    close_col = _find_column(result.columns, ("close", "收盘", "收盘价"))
    volume_col = _find_column(result.columns, ("volume", "vol", "成交量"))
    date_col = _find_column(result.columns, ("trade_date", "date", "交易日期", "日期"))
    symbol_col = _find_column(result.columns, ("ts_code", "symbol", "code", "证券代码", "股票代码"))

    required = {
        "open": open_col,
        "high": high_col,
        "low": low_col,
        "close": close_col,
        "volume": volume_col,
        "trade_date": date_col
    }
    missing = [name for name, column in required.items() if column is None]
    if missing:
        raise ValueError("missing required columns: " + ", ".join(missing))

    result["_strategy_order"] = np.arange(len(result))
    sort_columns = ([symbol_col] if symbol_col is not None else []) + [date_col]
    result = result.sort_values(sort_columns, kind="mergesort")

    if symbol_col is None:
        result = _calculate_group(
            result, open_col, high_col, low_col, close_col, volume_col
        )
    else:
        parts = []
        for _, group in result.groupby(symbol_col, sort=False, dropna=False):
            parts.append(
                _calculate_group(
                    group, open_col, high_col, low_col, close_col, volume_col
                )
            )
        result = pd.concat(parts, axis=0) if parts else result

    result = result.sort_values("_strategy_order", kind="mergesort")
    result = result.drop(columns=["_strategy_order"])
    result.index = df.index
    return result
