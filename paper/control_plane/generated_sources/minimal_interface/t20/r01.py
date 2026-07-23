import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "a_share_explainable_tmlv_score",
    "version": "1.0.0",
    "frequency": "daily",
    "market": "A-share",
    "description": "结合趋势、动量、流动性和波动率的可解释截面评分策略，并对各条件设置独立退出逻辑。",
    "required_columns": ["trade_date", "close", "high", "low"],
    "required_one_of": {
        "security": ["ts_code", "symbol", "code"],
        "liquidity": ["amount", "volume", "vol"],
    },
    "score_weights": {
        "trend": 0.35,
        "momentum": 0.30,
        "liquidity": 0.20,
        "volatility": 0.15,
    },
    "entry_logic": {
        "score": "composite_score >= 70",
        "trend": "close > MA20 > MA60 and MA20 rising",
        "momentum": "20-day return > 5% and 5-day return > -2%",
        "liquidity": "20-day average liquidity is available and current liquidity >= 60% of its 20-day average",
        "volatility": "20-day annualized volatility <= 60% and ATR14/close <= 8%",
    },
    "exit_logic": {
        "trend_exit": "close < MA20 or MA20 <= MA60",
        "momentum_exit": "20-day return <= 0 or 5-day return <= -8%",
        "liquidity_exit": "current liquidity < 35% of its 20-day average",
        "volatility_exit": "20-day annualized volatility > 75% or ATR14/close > 10%",
        "score_exit": "composite_score < 45",
    },
    "signal_convention": "signal is 1 on entry, -1 on exit, and 0 otherwise; position is the resulting end-of-day research state",
    "lookahead_note": "All rolling features use the current and earlier rows only. Signals should be executed no earlier than the next tradable bar.",
}


def _first_existing(columns, candidates, label):
    for candidate in candidates:
        if candidate in columns:
            return candidate
    raise ValueError("Missing {} column; expected one of {}".format(label, candidates))


def _date_cross_section_rank(frame, value_column):
    return frame.groupby("trade_date", sort=False)[value_column].rank(
        method="average", pct=True, na_option="keep"
    ) * 100.0


def trade_function(df):
    if not isinstance(df, pd.DataFrame):
        raise TypeError("df must be a pandas DataFrame")
    if df.empty:
        result = df.copy()
        for column in (
            "trend_score", "momentum_score", "liquidity_score",
            "volatility_score", "composite_score", "entry_condition",
            "exit_condition", "exit_reason", "signal", "position"
        ):
            result[column] = pd.Series(index=result.index, dtype="object")
        return result

    required = {"trade_date", "close", "high", "low"}
    missing = sorted(required.difference(df.columns), key=str.casefold)
    if missing:
        raise ValueError("Missing required columns: {}".format(", ".join(missing)))

    security_column = _first_existing(df.columns, ("ts_code", "symbol", "code"), "security")
    liquidity_column = _first_existing(df.columns, ("amount", "volume", "vol"), "liquidity")

    result = df.copy()
    result["_original_order"] = np.arange(len(result))
    result["trade_date"] = pd.to_datetime(result["trade_date"], errors="coerce")
    if result["trade_date"].isna().any():
        raise ValueError("trade_date contains invalid or missing values")

    numeric_columns = ["close", "high", "low", liquidity_column]
    if "pre_close" in result.columns:
        numeric_columns.append("pre_close")
    for column in numeric_columns:
        result[column] = pd.to_numeric(result[column], errors="coerce")

    result = result.sort_values(
        [security_column, "trade_date", "_original_order"], kind="mergesort"
    ).reset_index(drop=True)
    grouped = result.groupby(security_column, sort=False, group_keys=False)

    result["ma20"] = grouped["close"].transform(
        lambda series: series.rolling(20, min_periods=20).mean()
    )
    result["ma60"] = grouped["close"].transform(
        lambda series: series.rolling(60, min_periods=60).mean()
    )
    result["ma20_slope_5d"] = grouped["ma20"].transform(
        lambda series: series.pct_change(5, fill_method=None)
    )
    result["return_5d"] = grouped["close"].transform(
        lambda series: series.pct_change(5, fill_method=None)
    )
    result["return_20d"] = grouped["close"].transform(
        lambda series: series.pct_change(20, fill_method=None)
    )
    result["daily_return"] = grouped["close"].transform(
        lambda series: series.pct_change(fill_method=None)
    )
    result["annualized_volatility_20d"] = grouped["daily_return"].transform(
        lambda series: series.rolling(20, min_periods=20).std(ddof=0)
    ) * np.sqrt(252.0)

    previous_close = grouped["close"].shift(1)
    true_range = pd.concat(
        [
            result["high"] - result["low"],
            (result["high"] - previous_close).abs(),
            (result["low"] - previous_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    result["atr14"] = true_range.groupby(result[security_column], sort=False).transform(
        lambda series: series.rolling(14, min_periods=14).mean()
    )
    result["atr_ratio"] = result["atr14"] / result["close"].replace(0, np.nan)

    liquidity = result[liquidity_column].where(result[liquidity_column] > 0)
    result["liquidity_20d"] = liquidity.groupby(
        result[security_column], sort=False
    ).transform(lambda series: series.rolling(20, min_periods=20).mean())
    result["liquidity_ratio"] = liquidity / result["liquidity_20d"].replace(0, np.nan)

    result["trend_raw"] = (
        0.55 * (result["close"] / result["ma20"] - 1.0)
        + 0.30 * (result["ma20"] / result["ma60"] - 1.0)
        + 0.15 * result["ma20_slope_5d"]
    )
    result["momentum_raw"] = 0.70 * result["return_20d"] + 0.30 * result["return_5d"]
    result["liquidity_raw"] = np.log1p(result["liquidity_20d"])
    result["volatility_raw"] = -(
        0.65 * result["annualized_volatility_20d"] + 0.35 * result["atr_ratio"]
    )

    result["trend_score"] = _date_cross_section_rank(result, "trend_raw")
    result["momentum_score"] = _date_cross_section_rank(result, "momentum_raw")
    result["liquidity_score"] = _date_cross_section_rank(result, "liquidity_raw")
    result["volatility_score"] = _date_cross_section_rank(result, "volatility_raw")
    result["composite_score"] = (
        0.35 * result["trend_score"]
        + 0.30 * result["momentum_score"]
        + 0.20 * result["liquidity_score"]
        + 0.15 * result["volatility_score"]
    )

    valid_features = result[
        [
            "ma20", "ma60", "ma20_slope_5d", "return_5d", "return_20d",
            "liquidity_20d", "liquidity_ratio", "annualized_volatility_20d",
            "atr_ratio", "composite_score",
        ]
    ].notna().all(axis=1)

    trend_entry = (
        (result["close"] > result["ma20"])
        & (result["ma20"] > result["ma60"])
        & (result["ma20_slope_5d"] > 0)
    )
    momentum_entry = (result["return_20d"] > 0.05) & (result["return_5d"] > -0.02)
    liquidity_entry = result["liquidity_ratio"] >= 0.60
    volatility_entry = (
        (result["annualized_volatility_20d"] <= 0.60)
        & (result["atr_ratio"] <= 0.08)
    )
    result["entry_condition"] = (
        valid_features
        & (result["composite_score"] >= 70.0)
        & trend_entry
        & momentum_entry
        & liquidity_entry
        & volatility_entry
    )

    trend_exit = (result["close"] < result["ma20"]) | (result["ma20"] <= result["ma60"])
    momentum_exit = (result["return_20d"] <= 0.0) | (result["return_5d"] <= -0.08)
    liquidity_exit = result["liquidity_ratio"] < 0.35
    volatility_exit = (
        (result["annualized_volatility_20d"] > 0.75)
        | (result["atr_ratio"] > 0.10)
    )
    score_exit = result["composite_score"] < 45.0
    result["exit_condition"] = (
        trend_exit | momentum_exit | liquidity_exit | volatility_exit | score_exit
    ).fillna(False)

    reasons = np.full(len(result), "", dtype=object)
    exit_checks = (
        (trend_exit.fillna(False), "trend_exit"),
        (momentum_exit.fillna(False), "momentum_exit"),
        (liquidity_exit.fillna(False), "liquidity_exit"),
        (volatility_exit.fillna(False), "volatility_exit"),
        (score_exit.fillna(False), "score_exit"),
    )
    for mask, label in exit_checks:
        selected = mask.to_numpy()
        reasons[selected] = np.where(
            reasons[selected] == "", label, reasons[selected] + "|" + label
        )
    result["exit_reason"] = reasons

    result["signal"] = 0
    result["position"] = 0
    for _, indices in result.groupby(security_column, sort=False).groups.items():
        holding = 0
        for index in indices:
            if holding == 0 and bool(result.at[index, "entry_condition"]):
                result.at[index, "signal"] = 1
                holding = 1
            elif holding == 1 and bool(result.at[index, "exit_condition"]):
                result.at[index, "signal"] = -1
                holding = 0
            result.at[index, "position"] = holding

    result["signal"] = result["signal"].astype("int8")
    result["position"] = result["position"].astype("int8")
    result = result.sort_values("_original_order", kind="mergesort").drop(
        columns=["_original_order"]
    )
    return result
