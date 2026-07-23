import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "mid_term_trend_low_volatility",
    "hypothesis": "中期上涨趋势中，近期波动率较低的股票通常具有更稳定的趋势延续性；当价格或均线趋势转弱时退出。",
    "sort_spec": [
        {"field": "score", "ascending": False},
        {"field": "volatility_20d", "ascending": True},
    ],
    "portfolio_num_j": 20,
    "portfolio_num_i": 5,
    "required_fields": ["trade_date", "open", "high", "low", "close", "volume"],
    "universe_assumption": "A股日频可交易股票池；停牌、涨跌停和流动性约束由上游交易系统处理。",
    "validation": {
        "signal_timing": "所有指标仅使用当日及历史数据，信号由 finalize_signals 统一生成。",
        "suggested_checks": ["offline_smoke", "perf_smoke", "fixed_date_topn_slice"],
    },
    "expected_market_regimes": ["中期上升趋势", "低至中等波动的趋势行情"],
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.copy().sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    df["return_1d"] = df["close"].pct_change()
    df["ma_20"] = df["close"].rolling(window=20, min_periods=20).mean()
    df["ma_60"] = df["close"].rolling(window=60, min_periods=60).mean()
    df["ma_20_prev_5"] = df["ma_20"].shift(5)
    df["volatility_20d"] = df["return_1d"].rolling(window=20, min_periods=20).std()

    df["trend_strength"] = df["close"] / df["ma_60"] - 1.0
    df["ma_20_slope_5d"] = df["ma_20"] / df["ma_20_prev_5"] - 1.0
    df["score"] = (
        df["trend_strength"]
        + df["ma_20_slope_5d"]
        - df["volatility_20d"]
    ).replace([float("inf"), float("-inf")], pd.NA).fillna(-1.0)

    buy_cond = (
        (df["close"] > df["ma_20"])
        & (df["ma_20"] > df["ma_60"])
        & (df["ma_20_slope_5d"] > 0)
        & df["volatility_20d"].notna()
    ).fillna(False)

    sell_cond = (
        (df["close"] < df["ma_20"])
        | (df["ma_20"] < df["ma_60"])
        | (df["ma_20_slope_5d"] <= 0)
    ).fillna(False)

    return finalize_signals(df, buy_cond, sell_cond)
