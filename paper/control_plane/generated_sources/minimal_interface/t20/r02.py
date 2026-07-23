import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "explainable_trend_momentum_liquidity_volatility",
    "market": "A-share",
    "frequency": "daily",
    "minimum_history": 60,
    "signal_timing": "Signals use data available through the current row and are intended for next-bar execution.",
    "score_range": [0, 100],
    "entry_rule": "Enter when all four 25-point conditions pass and the total score is at least 75.",
    "exit_rules": {
        "trend": "Exit when close falls below MA20 or MA20 falls below MA60.",
        "momentum": "Exit when 20-day return is non-positive, 5-day return is below -5%, or 20-day return reaches 45%.",
        "liquidity": "Exit when 20-day average traded value is below 50% of its 60-day average or current volume is non-positive.",
        "volatility": "Exit when ATR20/close is above 8% or below 0.5%.",
        "score": "Exit when the composite score falls below 50.",
    },
    "output_columns": {
        "strategy_score": "Composite score from 0 to 100.",
        "entry_signal": "True on a qualifying entry row.",
        "exit_signal": "True when at least one explicit exit rule is met.",
        "target_position": "Stateful target position: 1 for long and 0 for flat.",
        "signal": "Position change: 1 entry, -1 exit, 0 otherwise.",
    },
}


def trade_function(df):
    required = {"trade_date", "close", "high", "low", "volume"}
    missing = sorted(required.difference(df.columns), key=str.casefold)
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(missing))

    result = df.copy()
    result["__original_order"] = np.arange(len(result))

    symbol_candidates = ["ts_code", "symbol", "code", "ticker"]
    symbol_col = next((column for column in symbol_candidates if column in result.columns), None)
    if symbol_col is None:
        symbol_col = "__strategy_symbol"
        result[symbol_col] = "__single_asset__"

    result["trade_date"] = pd.to_datetime(result["trade_date"])
    result = result.sort_values(
        [symbol_col, "trade_date", "__original_order"],
        kind="mergesort",
    ).reset_index(drop=True)

    grouped = result.groupby(symbol_col, sort=False, group_keys=False)
    close = pd.to_numeric(result["close"], errors="coerce")
    high = pd.to_numeric(result["high"], errors="coerce")
    low = pd.to_numeric(result["low"], errors="coerce")
    volume = pd.to_numeric(result["volume"], errors="coerce")

    result["ma20"] = grouped["close"].transform(
        lambda values: pd.to_numeric(values, errors="coerce").rolling(20, min_periods=20).mean()
    )
    result["ma60"] = grouped["close"].transform(
        lambda values: pd.to_numeric(values, errors="coerce").rolling(60, min_periods=60).mean()
    )
    result["return_5d"] = grouped["close"].transform(
        lambda values: pd.to_numeric(values, errors="coerce").pct_change(5, fill_method=None)
    )
    result["return_20d"] = grouped["close"].transform(
        lambda values: pd.to_numeric(values, errors="coerce").pct_change(20, fill_method=None)
    )

    if "amount" in result.columns:
        traded_value = pd.to_numeric(result["amount"], errors="coerce")
    else:
        traded_value = close * volume
    result["traded_value"] = traded_value
    value_grouped = result.groupby(symbol_col, sort=False)["traded_value"]
    result["traded_value_ma20"] = value_grouped.transform(
        lambda values: values.rolling(20, min_periods=20).mean()
    )
    result["traded_value_ma60"] = value_grouped.transform(
        lambda values: values.rolling(60, min_periods=60).mean()
    )
    result["liquidity_ratio"] = (
        result["traded_value_ma20"] / result["traded_value_ma60"].replace(0, np.nan)
    )

    previous_close = grouped["close"].shift(1)
    true_range = pd.concat(
        [
            high - low,
            (high - previous_close).abs(),
            (low - previous_close).abs(),
        ],
        axis=1,
    ).max(axis=1, skipna=False)
    result["true_range"] = true_range
    tr_grouped = result.groupby(symbol_col, sort=False)["true_range"]
    result["atr20"] = tr_grouped.transform(
        lambda values: values.rolling(20, min_periods=20).mean()
    )
    result["atr_pct"] = result["atr20"] / close.replace(0, np.nan)

    result["trend_condition"] = (
        (close > result["ma20"])
        & (result["ma20"] > result["ma60"])
    )
    result["momentum_condition"] = (
        (result["return_5d"] > 0)
        & (result["return_20d"] > 0)
        & (result["return_20d"] < 0.35)
    )
    result["liquidity_condition"] = (
        (result["liquidity_ratio"] >= 0.80)
        & (volume > 0)
    )
    result["volatility_condition"] = (
        (result["atr_pct"] >= 0.01)
        & (result["atr_pct"] <= 0.06)
    )

    score_columns = [
        "trend_condition",
        "momentum_condition",
        "liquidity_condition",
        "volatility_condition",
    ]
    result["strategy_score"] = result[score_columns].astype(int).sum(axis=1) * 25

    result["trend_exit"] = (
        (close < result["ma20"])
        | (result["ma20"] < result["ma60"])
    )
    result["momentum_exit"] = (
        (result["return_20d"] <= 0)
        | (result["return_5d"] < -0.05)
        | (result["return_20d"] >= 0.45)
    )
    result["liquidity_exit"] = (
        (result["liquidity_ratio"] < 0.50)
        | (volume <= 0)
    )
    result["volatility_exit"] = (
        (result["atr_pct"] > 0.08)
        | (result["atr_pct"] < 0.005)
    )
    result["score_exit"] = result["strategy_score"] < 50

    indicators_ready = result[
        ["ma20", "ma60", "return_5d", "return_20d", "liquidity_ratio", "atr_pct"]
    ].notna().all(axis=1)
    valid_price = close.notna() & high.notna() & low.notna() & (close > 0)
    result["entry_signal"] = (
        indicators_ready
        & valid_price
        & (result["strategy_score"] >= 75)
        & result[score_columns].all(axis=1)
    )
    result["exit_signal"] = indicators_ready & result[
        ["trend_exit", "momentum_exit", "liquidity_exit", "volatility_exit", "score_exit"]
    ].any(axis=1)

    target_position = pd.Series(0, index=result.index, dtype="int8")
    for _, indices in result.groupby(symbol_col, sort=False).groups.items():
        position = 0
        for index in indices:
            if position == 1 and bool(result.at[index, "exit_signal"]):
                position = 0
            elif position == 0 and bool(result.at[index, "entry_signal"]):
                position = 1
            target_position.at[index] = position

    result["target_position"] = target_position
    previous_position = result.groupby(symbol_col, sort=False)["target_position"].shift(1).fillna(0)
    result["signal"] = (result["target_position"] - previous_position).astype("int8")

    result = result.sort_values("__original_order", kind="mergesort")
    result = result.drop(columns=["__original_order", "true_range"])
    if symbol_col == "__strategy_symbol":
        result = result.drop(columns=[symbol_col])
    return result.reset_index(drop=True)
