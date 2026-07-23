import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "stable_liquidity_midterm_strength",
    "description": "在流动性稳定的股票中选择中期强势、短期不过热的候选。",
    "frequency": "daily",
    "lookback_days": 60,
    "required_columns": ["trade_date", "close"],
    "optional_columns": ["stock_code", "ts_code", "symbol", "amount", "turnover", "volume", "vol"],
    "signal_column": "signal",
    "score_column": "strategy_score",
}


def trade_function(df):
    result = df.copy()
    if result.empty:
        result["strategy_score"] = pd.Series(index=result.index, dtype=float)
        result["signal"] = pd.Series(index=result.index, dtype=np.int8)
        return result

    required = {"trade_date", "close"}
    missing = required.difference(result.columns)
    if missing:
        raise ValueError("missing required columns: " + ", ".join(sorted(missing)))

    code_col = next(
        (col for col in ("stock_code", "ts_code", "symbol", "code") if col in result.columns),
        None,
    )
    liquidity_col = next(
        (col for col in ("amount", "turnover", "volume", "vol") if col in result.columns),
        None,
    )
    if code_col is None:
        result["_strategy_code"] = "__single_asset__"
        code_col = "_strategy_code"

    result["_strategy_order"] = np.arange(len(result))
    result["trade_date"] = pd.to_datetime(result["trade_date"], errors="coerce")
    result["close"] = pd.to_numeric(result["close"], errors="coerce")
    result = result.sort_values([code_col, "trade_date", "_strategy_order"], kind="mergesort")

    grouped_close = result.groupby(code_col, sort=False)["close"]
    result["_ret_10"] = grouped_close.pct_change(10, fill_method=None)
    result["_ret_20"] = grouped_close.pct_change(20, fill_method=None)
    result["_ret_60"] = grouped_close.pct_change(60, fill_method=None)

    if liquidity_col is not None:
        result["_liquidity"] = pd.to_numeric(result[liquidity_col], errors="coerce")
        grouped_liquidity = result.groupby(code_col, sort=False)["_liquidity"]
        result["_liq_mean_20"] = grouped_liquidity.transform(
            lambda s: s.rolling(20, min_periods=15).mean()
        )
        result["_liq_std_20"] = grouped_liquidity.transform(
            lambda s: s.rolling(20, min_periods=15).std(ddof=0)
        )
        result["_liq_cv_20"] = result["_liq_std_20"].div(
            result["_liq_mean_20"].abs().replace(0, np.nan)
        )
    else:
        result["_liq_mean_20"] = 1.0
        result["_liq_cv_20"] = 0.0

    by_date = result.groupby("trade_date", sort=False)

    def percentile_rank(series):
        return series.rank(method="average", pct=True)

    result["_rank_ret_20"] = by_date["_ret_20"].transform(percentile_rank)
    result["_rank_ret_60"] = by_date["_ret_60"].transform(percentile_rank)
    result["_rank_ret_10"] = by_date["_ret_10"].transform(percentile_rank)
    result["_rank_liquidity"] = by_date["_liq_mean_20"].transform(percentile_rank)
    result["_rank_liq_stability"] = by_date["_liq_cv_20"].transform(percentile_rank)

    medium_strength = (
        0.45 * result["_rank_ret_60"] + 0.35 * result["_rank_ret_20"]
    )
    liquidity_quality = (
        0.15 * result["_rank_liquidity"]
        + 0.05 * (1.0 - result["_rank_liq_stability"])
    )
    short_heat_penalty = (
        (result["_rank_ret_10"] - 0.70).clip(lower=0.0) * 0.50
        + (result["_ret_10"] - 0.15).clip(lower=0.0) * 1.50
    )
    result["strategy_score"] = medium_strength + liquidity_quality - short_heat_penalty

    eligible = (
        result["_ret_60"].gt(0.0)
        & result["_ret_20"].gt(0.0)
        & result["_ret_10"].between(-0.05, 0.15, inclusive="both")
        & result["_rank_ret_60"].ge(0.60)
        & result["_rank_ret_10"].le(0.85)
        & result["_rank_liquidity"].ge(0.40)
        & result["_rank_liq_stability"].le(0.60)
    )
    result["signal"] = eligible.fillna(False).astype(np.int8)
    result.loc[result["signal"].eq(0), "strategy_score"] = np.nan

    helper_columns = [col for col in result.columns if col.startswith("_strategy_")]
    helper_columns += [
        "_liquidity",
        "_ret_10",
        "_ret_20",
        "_ret_60",
        "_liq_mean_20",
        "_liq_std_20",
        "_liq_cv_20",
        "_rank_ret_10",
        "_rank_ret_20",
        "_rank_ret_60",
        "_rank_liquidity",
        "_rank_liq_stability",
    ]
    result = result.drop(columns=[col for col in helper_columns if col in result.columns])
    return result.sort_values("_strategy_order", kind="mergesort").drop(
        columns="_strategy_order", errors="ignore"
    )
