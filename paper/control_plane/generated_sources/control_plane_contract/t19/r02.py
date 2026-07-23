import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "medium_trend_pullback_restrength",
    "hypothesis": "中期趋势向上且均线继续抬升时，短期回踩均线后重新站回均线，通常意味着趋势延续概率提高。",
    "sort_spec": [{"column": "score", "ascending": False}],
    "portfolio_num_j": 1,
    "portfolio_num_i": 10,
    "required_fields": ["trade_date", "open", "high", "low", "close", "volume"],
    "universe_assumption": "已完成基础可交易性过滤的A股日线股票池。",
    "validation": "按trade_date排序后计算均线及滞后量；使用滚动样本外回测，并按市场阶段检验收益、回撤、换手率和交易成本敏感性。",
    "expected_market_regimes": ["中期上升趋势", "趋势内温和回调", "震荡偏强"],
}


def trade_function(df):
    df = preprocess_ohlcv(df).copy()
    df = df.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    close = df["close"]
    ma10 = close.rolling(10, min_periods=10).mean()
    ma20 = close.rolling(20, min_periods=20).mean()
    ma60 = close.rolling(60, min_periods=60).mean()

    df["ma10"] = ma10
    df["ma20"] = ma20
    df["ma60"] = ma60

    medium_trend_up = (ma20 > ma60) & (ma60 > ma60.shift(5))
    recent_pullback = (
        close.shift(1).rolling(5, min_periods=5).min()
        <= ma20.shift(1).rolling(5, min_periods=5).max() * 1.01
    )
    restrength = (close > ma10) & (close.shift(1) <= ma10.shift(1)) & (close > close.shift(1))

    buy_cond = (medium_trend_up & recent_pullback & restrength).fillna(False)
    sell_cond = (
        ((close < ma20) & (close.shift(1) < ma20.shift(1))) | (ma20 < ma60)
    ).fillna(False)

    trend_score = (ma20 / ma60 - 1.0).clip(lower=-0.2, upper=0.2)
    strength_score = (close / ma10 - 1.0).clip(lower=-0.1, upper=0.1)
    df["score"] = (trend_score * 100.0 + strength_score * 50.0).fillna(0.0).astype(float)

    return finalize_signals(df, buy_cond, sell_cond)
