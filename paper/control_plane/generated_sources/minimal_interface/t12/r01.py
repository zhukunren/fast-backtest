import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "同步加速非极端涨幅",
    "description": "选择收益率、成交量和成交额同步加速，且单日涨幅不过度极端的股票。",
    "frequency": "daily",
    "required_columns": ["trade_date", "stock_code", "close", "volume", "amount"],
    "signal_column": "signal",
    "score_column": "score",
    "parameters": {
        "max_daily_return": 0.095,
        "min_daily_return": 0.0,
    },
}


def trade_function(df):
    required = set(STRATEGY_META["required_columns"])
    missing = sorted(required.difference(df.columns), key=str.casefold)
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(missing))

    result = df.copy()
    result["_input_order"] = np.arange(len(result))
    result["trade_date"] = pd.to_datetime(result["trade_date"], errors="coerce")
    result = result.sort_values(
        ["stock_code", "trade_date", "_input_order"],
        kind="mergesort",
    )

    grouped = result.groupby("stock_code", sort=False, observed=True)
    result["daily_return"] = grouped["close"].pct_change(fill_method=None)
    result["volume_growth"] = grouped["volume"].pct_change(fill_method=None)
    result["amount_growth"] = grouped["amount"].pct_change(fill_method=None)

    result["return_acceleration"] = (
        result["daily_return"]
        - grouped["daily_return"].shift(1)
    )
    result["volume_acceleration"] = (
        result["volume_growth"]
        - grouped["volume_growth"].shift(1)
    )
    result["amount_acceleration"] = (
        result["amount_growth"]
        - grouped["amount_growth"].shift(1)
    )

    finite_inputs = np.isfinite(
        result[
            [
                "daily_return",
                "return_acceleration",
                "volume_acceleration",
                "amount_acceleration",
            ]
        ]
    ).all(axis=1)

    result["signal"] = (
        finite_inputs
        & result["daily_return"].gt(
            STRATEGY_META["parameters"]["min_daily_return"]
        )
        & result["daily_return"].le(
            STRATEGY_META["parameters"]["max_daily_return"]
        )
        & result["return_acceleration"].gt(0)
        & result["volume_growth"].gt(0)
        & result["volume_acceleration"].gt(0)
        & result["amount_growth"].gt(0)
        & result["amount_acceleration"].gt(0)
    )

    score_parts = []
    for column in (
        "return_acceleration",
        "volume_acceleration",
        "amount_acceleration",
    ):
        percentile = result.groupby(
            "trade_date", sort=False, observed=True
        )[column].rank(method="average", pct=True)
        score_parts.append(percentile)

    result["score"] = pd.concat(score_parts, axis=1).mean(axis=1)
    result.loc[~result["signal"], "score"] = 0.0

    result = result.sort_values("_input_order", kind="mergesort")
    return result.drop(columns=["_input_order"])
