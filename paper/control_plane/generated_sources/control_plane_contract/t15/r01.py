import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "ema_price_position_cross_confirmation",
    "hypothesis": "短期指数均线上穿长期指数均线后，要求交叉状态和收盘价位置连续两日确认，可减少单日价格噪声造成的误触发；反向条件用于退出。",
    "sort_spec": {"column": "score", "ascending": False},
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "close"],
    "universe_assumption": "A股日频、已完成基础可交易性过滤的股票池，单只股票数据按时间连续排列。",
    "validation": "使用固定日期截面和离线回测检查信号确定性、两日确认约束、未来数据隔离及不同市场阶段表现。",
    "expected_market_regimes": ["趋势形成期", "中期上升趋势", "震荡转趋势"],
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.sort_values("trade_date", kind="mergesort").copy()

    close = pd.to_numeric(df["close"], errors="coerce")
    df["ema_fast"] = close.ewm(span=10, adjust=False, min_periods=10).mean()
    df["ema_slow"] = close.ewm(span=30, adjust=False, min_periods=30).mean()

    bullish = (df["ema_fast"] > df["ema_slow"]) & (close > df["ema_fast"])
    bearish = (df["ema_fast"] < df["ema_slow"]) & (close < df["ema_fast"])

    bullish_prev = bullish.shift(1, fill_value=False)
    bullish_two_back = bullish.shift(2, fill_value=False)
    bearish_prev = bearish.shift(1, fill_value=False)
    bearish_two_back = bearish.shift(2, fill_value=False)

    buy_cond = (bullish & bullish_prev & ~bullish_two_back).fillna(False)
    sell_cond = (bearish & bearish_prev & ~bearish_two_back).fillna(False)

    slow_safe = df["ema_slow"].where(df["ema_slow"].ne(0))
    fast_safe = df["ema_fast"].where(df["ema_fast"].ne(0))
    trend_strength = (df["ema_fast"] - df["ema_slow"]) / slow_safe
    price_position = (close - df["ema_fast"]) / fast_safe
    df["score"] = (trend_strength + price_position).replace([float("inf"), float("-inf")], pd.NA).fillna(0.0).astype(float)

    return finalize_signals(df, buy_cond, sell_cond)
