import pandas as pd

from strategy_helpers import preprocess_ohlcv, finalize_signals


STRATEGY_META = {
    "name": "medium_trend_pullback_restrengthening",
    "hypothesis": "中期趋势保持向上时，短期回踩均线后重新站上均线并转强，后续更可能延续上行。",
    "sort_spec": {"score": "descending"},
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "open", "high", "low", "close", "volume"],
    "universe_assumption": "A股日频、已完成基础可交易性过滤的股票池。",
    "validation": "按交易日滚动回测，并分年度、牛熊震荡阶段检验收益、回撤、换手率和参数稳定性。",
    "expected_market_regimes": ["中期上升趋势", "趋势内温和回调", "流动性正常的结构性行情"],
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.copy().sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    df["ma_10"] = df["close"].rolling(10, min_periods=10).mean()
    df["ma_20"] = df["close"].rolling(20, min_periods=20).mean()
    df["ma_60"] = df["close"].rolling(60, min_periods=60).mean()

    df = df.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    ma_60_prev_5 = df["ma_60"].shift(5)
    prev_close = df["close"].shift(1)
    prev_low = df["low"].shift(1)
    prev_ma_10 = df["ma_10"].shift(1)
    prev_ma_20 = df["ma_20"].shift(1)

    medium_up = (df["ma_20"] > df["ma_60"]) & (df["ma_60"] > ma_60_prev_5)
    prior_pullback = (prev_low <= prev_ma_20 * 1.01) & (prev_close >= prev_ma_20 * 0.97)
    restrengthening = (df["close"] > df["ma_10"]) & (df["close"] > prev_close)

    buy_cond = (medium_up & prior_pullback & restrengthening).fillna(False)
    sell_cond = ((df["close"] < df["ma_20"]) | (df["ma_20"] < df["ma_60"])).fillna(False)

    trend_strength = (df["ma_20"] / df["ma_60"] - 1.0).clip(lower=-0.2, upper=0.2)
    rebound_strength = (df["close"] / df["ma_10"] - 1.0).clip(lower=-0.2, upper=0.2)
    pullback_quality = (1.0 - (prev_low / prev_ma_20 - 1.0).abs()).clip(lower=0.0, upper=1.0)
    df["score"] = (100.0 * trend_strength + 50.0 * rebound_strength + pullback_quality).fillna(0.0)

    return finalize_signals(df, buy_cond, sell_cond)
