import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "medium_trend_pullback_restrength",
    "hypothesis": "中期趋势保持向上时，短期回踩20日均线但未破坏中期结构，随后重新站上均线并转强，可能形成更有利的顺势入场点。",
    "sort_spec": [{"column": "score", "ascending": False}],
    "portfolio_num_j": 5,
    "portfolio_num_i": 10,
    "required_fields": ["trade_date", "open", "high", "low", "close", "volume"],
    "universe_assumption": "输入为已完成基础可交易性过滤的A股日线单证券时间序列。",
    "validation": "使用滚动样本外回测，检查不同年份、市场风格和交易成本假设下的收益、回撤、换手率及信号稳定性。",
    "expected_market_regimes": ["中期上升趋势", "趋势中的温和回调", "震荡偏强市场"],
}


def trade_function(df):
    data = preprocess_ohlcv(df)
    data = data.sort_values("trade_date", kind="mergesort").copy()

    close = pd.to_numeric(data["close"], errors="coerce")
    low = pd.to_numeric(data["low"], errors="coerce")
    volume = pd.to_numeric(data["volume"], errors="coerce")

    ma_10 = close.rolling(10, min_periods=10).mean()
    ma_20 = close.rolling(20, min_periods=20).mean()
    ma_60 = close.rolling(60, min_periods=60).mean()
    volume_ma_20 = volume.rolling(20, min_periods=20).mean()

    prior_close = close.shift(1)
    prior_ma_20 = ma_20.shift(1)
    ma_60_prior_10 = ma_60.shift(10)
    prior_pullback = ((low <= ma_20 * 1.01) & (close >= ma_60)).shift(1)
    recent_pullback = prior_pullback.rolling(5, min_periods=1).max().fillna(False).astype(bool)

    medium_trend_up = (close > ma_60) & (ma_20 > ma_60) & (ma_60 > ma_60_prior_10)
    restrength = (close > ma_20) & (prior_close <= prior_ma_20) & (close > ma_10)
    volume_confirm = volume >= volume_ma_20 * 0.8

    buy_cond = (medium_trend_up & recent_pullback & restrength & volume_confirm).fillna(False)
    sell_cond = ((close < ma_20) | (ma_20 < ma_60)).fillna(False)

    trend_strength = ((ma_20 / ma_60) - 1.0).clip(lower=-0.2, upper=0.2)
    rebound_strength = ((close / ma_20) - 1.0).clip(lower=-0.1, upper=0.1)
    data["score"] = (trend_strength * 100.0 + rebound_strength * 50.0).fillna(0.0).astype(float)

    return finalize_signals(data, buy_cond, sell_cond)
