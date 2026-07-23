import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "medium_trend_low_volatility",
    "hypothesis": "中期上涨趋势保持时，近期实现波动率较低的股票通常具有更平稳的延续性；当中期均线结构或价格趋势转弱时退出。",
    "sort_spec": [{"column": "score", "ascending": False}],
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "open", "high", "low", "close", "volume"],
    "universe_assumption": "输入数据已属于可交易A股研究股票池，并已按单只股票分别调用策略。",
    "validation": "使用时间序列滚动回测，检查不同波动率和趋势市场中的收益、回撤、换手率及交易成本敏感性。",
    "expected_market_regimes": ["中期上涨", "低波动趋势延续", "趋势转弱或反转"]
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.copy().sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    returns = df["close"].pct_change()
    volatility_20 = returns.rolling(20, min_periods=20).std()
    ma_20 = df["close"].rolling(20, min_periods=20).mean()
    ma_60 = df["close"].rolling(60, min_periods=60).mean()
    ma_60_lag_10 = ma_60.shift(10)

    trend_strength = ma_20.div(ma_60).sub(1.0)
    trend_slope = ma_60.div(ma_60_lag_10).sub(1.0)
    df["score"] = (trend_strength + trend_slope - volatility_20).replace(
        [float("inf"), float("-inf")], pd.NA
    ).fillna(0.0).astype(float)

    buy_cond = (
        (df["close"] > ma_60)
        & (ma_20 > ma_60)
        & (ma_60 > ma_60_lag_10)
        & volatility_20.notna()
    ).fillna(False)

    sell_cond = (
        (df["close"] < ma_60)
        | (ma_20 < ma_60)
        | (ma_60 < ma_60_lag_10)
    ).fillna(False)

    return finalize_signals(df, buy_cond, sell_cond)
