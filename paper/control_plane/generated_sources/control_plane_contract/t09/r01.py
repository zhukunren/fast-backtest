import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "volatility_contraction_breakout_volume",
    "hypothesis": "波动率收缩表明抛压和分歧暂时下降；股价随后向上突破近期高点且成交量显著高于近期均值时，突破延续的概率更高。",
    "sort_spec": {"column": "score", "ascending": False},
    "portfolio_num_j": 1,
    "portfolio_num_i": 10,
    "required_fields": ["trade_date", "open", "high", "low", "close", "volume"],
    "universe_assumption": "输入数据已完成基础A股股票池过滤，并按单只证券提供连续的日频前复权OHLCV数据。",
    "validation": "使用滚动窗口参数和成交量阈值进行样本外验证，并按市场状态检查收益、回撤、换手率及突破后持有期表现。",
    "expected_market_regimes": ["震荡后转强", "上升趋势初期", "流动性充足的结构性行情"],
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.copy().sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    normalized_range = (df["high"] - df["low"]) / df["close"].where(df["close"] > 0)
    short_volatility = normalized_range.rolling(5, min_periods=5).mean()
    long_volatility = normalized_range.rolling(20, min_periods=20).mean()
    prior_contraction = (short_volatility < 0.70 * long_volatility).shift(1)

    prior_high = df["high"].rolling(20, min_periods=20).max().shift(1)
    prior_low = df["low"].rolling(10, min_periods=10).min().shift(1)
    prior_volume_mean = df["volume"].rolling(20, min_periods=20).mean().shift(1)

    breakout_strength = df["close"] / prior_high - 1.0
    volume_ratio = df["volume"] / prior_volume_mean
    contraction_ratio = short_volatility.shift(1) / long_volatility.shift(1)

    buy_cond = (
        prior_contraction
        & (df["close"] > prior_high)
        & (df["volume"] > prior_volume_mean)
        & (df["close"] > df["open"])
    ).fillna(False)
    sell_cond = (df["close"] < prior_low).fillna(False)

    df["score"] = (
        breakout_strength.clip(lower=0) * 100.0
        + (volume_ratio - 1.0).clip(lower=0)
        + (1.0 - contraction_ratio).clip(lower=0)
    ).replace([float("inf"), float("-inf")], 0.0).fillna(0.0)

    return finalize_signals(df, buy_cond, sell_cond)
