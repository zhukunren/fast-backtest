import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "multi_horizon_momentum_reversal_penalty",
    "market": "A-share",
    "frequency": "daily",
    "description": "Combine 5-day, 20-day, and 60-day returns into a momentum score and penalize short-term reversal.",
    "required_columns": ["trade_date", "close"],
    "output_columns": [
        "return_5d",
        "return_20d",
        "return_60d",
        "momentum_score_raw",
        "reversal_penalty",
        "momentum_score",
        "signal",
    ],
    "lookback_days": 60,
}


def _find_security_column(columns):
    for column in ("stock_code", "ts_code", "symbol", "code", "ticker", "security_id"):
        if column in columns:
            return column
    return None


def trade_function(df):
    if not isinstance(df, pd.DataFrame):
        raise TypeError("df must be a pandas DataFrame")

    required = {"trade_date", "close"}
    missing = sorted(required.difference(df.columns), key=str.casefold)
    if missing:
        raise ValueError("missing required columns: " + ", ".join(missing))

    result = df.copy()
    result["_original_order"] = np.arange(len(result))
    result["trade_date"] = pd.to_datetime(result["trade_date"], errors="coerce")
    result["close"] = pd.to_numeric(result["close"], errors="coerce")

    security_column = _find_security_column(result.columns)
    sort_columns = ([security_column] if security_column else []) + ["trade_date", "_original_order"]
    result = result.sort_values(sort_columns, kind="mergesort")

    if security_column:
        close_groups = result.groupby(security_column, sort=False, dropna=False)["close"]
        result["return_5d"] = close_groups.pct_change(5, fill_method=None)
        result["return_20d"] = close_groups.pct_change(20, fill_method=None)
        result["return_60d"] = close_groups.pct_change(60, fill_method=None)
    else:
        result["return_5d"] = result["close"].pct_change(5, fill_method=None)
        result["return_20d"] = result["close"].pct_change(20, fill_method=None)
        result["return_60d"] = result["close"].pct_change(60, fill_method=None)

    return_columns = ["return_5d", "return_20d", "return_60d"]
    if security_column:
        ranked = result.groupby("trade_date", sort=False)[return_columns].rank(
            method="average", pct=True
        )
        normalized = ranked.sub(0.5).mul(2.0)
    else:
        normalized = result[return_columns].clip(lower=-1.0, upper=1.0)

    result["momentum_score_raw"] = (
        0.20 * normalized["return_5d"]
        + 0.35 * normalized["return_20d"]
        + 0.45 * normalized["return_60d"]
    )

    medium_long_trend = 0.45 * normalized["return_20d"] + 0.55 * normalized["return_60d"]
    reversal_mask = (
        normalized["return_5d"].notna()
        & medium_long_trend.notna()
        & (np.sign(normalized["return_5d"]) != np.sign(medium_long_trend))
        & (medium_long_trend != 0.0)
    )
    reversal_strength = normalized["return_5d"].abs().clip(upper=1.0)
    result["reversal_penalty"] = np.where(reversal_mask, 0.30 * reversal_strength, 0.0)
    result["momentum_score"] = result["momentum_score_raw"] - result["reversal_penalty"]

    valid_history = result[return_columns].notna().all(axis=1)
    if security_column:
        score_rank = result.groupby("trade_date", sort=False)["momentum_score"].rank(
            method="average", pct=True
        )
        result["signal"] = (valid_history & score_rank.ge(0.80)).astype("int8")
    else:
        result["signal"] = (valid_history & result["momentum_score"].gt(0.0)).astype("int8")

    result = result.sort_values("_original_order", kind="mergesort").drop(columns="_original_order")
    return result
