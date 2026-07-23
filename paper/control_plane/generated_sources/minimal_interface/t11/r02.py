import pandas as pd


STRATEGY_META = {
    "name": "volume_climax_recovery_reversal",
    "market": "A-share",
    "frequency": "daily",
    "style": "event_driven_reversal",
    "description": "识别放量长阴事件，等待缩量企稳并收复阴线实体中位价后入场。",
    "required_columns": [
        "trade_date",
        "open",
        "high",
        "low",
        "close",
        "volume",
    ],
    "optional_symbol_columns": ["symbol", "ts_code", "code"],
    "signal_columns": ["entry_signal", "exit_signal", "position", "signal"],
    "parameters": {
        "baseline_window": 20,
        "event_min_return": -0.04,
        "event_min_body_ratio": 0.60,
        "event_min_volume_ratio": 1.80,
        "event_min_range_ratio": 1.30,
        "minimum_wait_days": 2,
        "recovery_window": 8,
        "stabilization_days": 3,
        "stabilization_low_tolerance": 0.01,
        "contraction_volume_ratio": 0.60,
        "maximum_holding_days": 10,
        "stop_loss": 0.05,
        "take_profit": 0.10,
    },
}


def _calculate_group(group):
    group = group.sort_values("trade_date", kind="mergesort").copy()

    baseline_window = STRATEGY_META["parameters"]["baseline_window"]
    prior_close = group["close"].shift(1)
    prior_volume_mean = (
        group["volume"].shift(1).rolling(baseline_window, min_periods=10).mean()
    )
    true_range = pd.concat(
        [
            group["high"] - group["low"],
            (group["high"] - prior_close).abs(),
            (group["low"] - prior_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    prior_range_mean = true_range.shift(1).rolling(
        baseline_window, min_periods=10
    ).mean()

    daily_return = group["close"].div(prior_close).sub(1.0)
    candle_range = (group["high"] - group["low"]).replace(0, pd.NA)
    body_ratio = (group["open"] - group["close"]).clip(lower=0).div(candle_range)
    volume_ratio = group["volume"].div(prior_volume_mean)
    range_ratio = true_range.div(prior_range_mean)

    event = (
        daily_return.le(STRATEGY_META["parameters"]["event_min_return"])
        & group["close"].lt(group["open"])
        & body_ratio.ge(STRATEGY_META["parameters"]["event_min_body_ratio"])
        & volume_ratio.ge(STRATEGY_META["parameters"]["event_min_volume_ratio"])
        & range_ratio.ge(STRATEGY_META["parameters"]["event_min_range_ratio"])
    ).fillna(False)

    last_event_number = pd.Series(
        range(len(group)), index=group.index, dtype="float64"
    ).where(event).ffill()
    bar_number = pd.Series(range(len(group)), index=group.index, dtype="float64")
    days_after_event = bar_number - last_event_number

    event_open = group["open"].where(event).ffill()
    event_close = group["close"].where(event).ffill()
    event_low = group["low"].where(event).ffill()
    event_volume = group["volume"].where(event).ffill()
    event_midpoint = (event_open + event_close) / 2.0

    stabilization_days = STRATEGY_META["parameters"]["stabilization_days"]
    recent_low = group["low"].rolling(
        stabilization_days, min_periods=stabilization_days
    ).min()
    recent_volume = group["volume"].rolling(
        stabilization_days, min_periods=stabilization_days
    ).mean()

    valid_event_age = days_after_event.between(
        STRATEGY_META["parameters"]["minimum_wait_days"],
        STRATEGY_META["parameters"]["recovery_window"],
    )
    low_is_stable = recent_low.ge(
        event_low
        * (1.0 - STRATEGY_META["parameters"]["stabilization_low_tolerance"])
    )
    volume_has_contracted = recent_volume.le(
        event_volume
        * STRATEGY_META["parameters"]["contraction_volume_ratio"]
    )
    price_has_recovered = (
        group["close"].ge(event_midpoint)
        & group["close"].gt(prior_close)
        & group["close"].gt(group["open"])
    )

    raw_entry = (
        valid_event_age
        & low_is_stable
        & volume_has_contracted
        & price_has_recovered
    ).fillna(False)

    entry_signal = pd.Series(False, index=group.index)
    exit_signal = pd.Series(False, index=group.index)
    position = pd.Series(0, index=group.index, dtype="int8")

    in_position = False
    entry_price = 0.0
    entry_event_low = 0.0
    holding_days = 0
    event_id_used = None

    for index in group.index:
        current_close = group.at[index, "close"]
        current_event_id = last_event_number.at[index]

        if not in_position:
            unused_event = pd.notna(current_event_id) and current_event_id != event_id_used
            if bool(raw_entry.at[index]) and unused_event:
                entry_signal.at[index] = True
                in_position = True
                entry_price = float(current_close)
                entry_event_low = float(event_low.at[index])
                holding_days = 0
                event_id_used = current_event_id
                position.at[index] = 1
        else:
            holding_days += 1
            event_stop = current_close < entry_event_low
            percentage_stop = current_close <= entry_price * (
                1.0 - STRATEGY_META["parameters"]["stop_loss"]
            )
            take_profit = current_close >= entry_price * (
                1.0 + STRATEGY_META["parameters"]["take_profit"]
            )
            timed_exit = holding_days >= STRATEGY_META["parameters"][
                "maximum_holding_days"
            ]

            if event_stop or percentage_stop or take_profit or timed_exit:
                exit_signal.at[index] = True
                in_position = False
            else:
                position.at[index] = 1

    group["volume_climax_event"] = event.astype("int8")
    group["days_after_event"] = days_after_event
    group["entry_signal"] = entry_signal.astype("int8")
    group["exit_signal"] = exit_signal.astype("int8")
    group["position"] = position
    group["signal"] = group["entry_signal"] - group["exit_signal"]
    return group


def trade_function(df):
    required = STRATEGY_META["required_columns"]
    missing = [column for column in required if column not in df.columns]
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(sorted(missing)))

    result = df.copy()
    result["trade_date"] = pd.to_datetime(result["trade_date"], errors="raise")

    symbol_column = next(
        (
            column
            for column in STRATEGY_META["optional_symbol_columns"]
            if column in result.columns
        ),
        None,
    )

    if symbol_column is None:
        result = _calculate_group(result)
    else:
        result = (
            result.groupby(symbol_column, sort=True, group_keys=False, dropna=False)
            .apply(_calculate_group)
            .reset_index(drop=True)
        )
        result = result.sort_values(
            ["trade_date", symbol_column], kind="mergesort"
        ).reset_index(drop=True)

    return result
