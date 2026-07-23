import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "near_high_mild_pullback_restrength",
    "hypothesis": "接近阶段新高的强势股在完成温和回调后重新走强，通常具有更好的短期延续性。",
    "sort_spec": {"column": "score", "ascending": False},
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "open", "high", "low", "close", "volume"],
    "universe_assumption": "A股日频可交易股票池，输入数据已按单只股票或等价的独立证券序列组织。",
    "validation": "使用滚动窗口和滞后值构造信号；所有特征仅使用当日及历史行情，并应检验不同市场阶段、交易成本和停牌涨跌停约束下的表现。",
    "expected_market_regimes": ["震荡偏强", "结构性上涨", "趋势延续"],
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.copy().sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    prior_60d_high = df["high"].rolling(60, min_periods=20).max().shift(1)
    prior_5d_high = df["high"].rolling(5, min_periods=3).max().shift(1)
    ma_10 = df["close"].rolling(10, min_periods=5).mean()
    ma_20 = df["close"].rolling(20, min_periods=10).mean()
    volume_ma_10 = df["volume"].rolling(10, min_periods=5).mean()
    previous_close = df["close"].shift(1)
    previous_ma_10 = ma_10.shift(1)

    previous_drawdown = previous_close / prior_60d_high - 1.0
    distance_to_high = df["close"] / prior_60d_high - 1.0
    one_day_return = df["close"].pct_change()

    mild_pullback = previous_drawdown.between(-0.08, -0.02)
    near_stage_high = distance_to_high.between(-0.06, 0.01)
    restrengthening = (
        (df["close"] > previous_close)
        & (df["close"] > ma_10)
        & (ma_10 >= previous_ma_10)
        & (df["close"] >= prior_5d_high * 0.99)
        & (one_day_return > 0.005)
        & (df["volume"] >= volume_ma_10 * 0.9)
    )
    trend_filter = ma_10 > ma_20

    buy_cond = (mild_pullback & near_stage_high & restrengthening & trend_filter).fillna(False)
    sell_cond = ((df["close"] < ma_10) | (distance_to_high < -0.12)).fillna(False)

    pullback_quality = (1.0 - (previous_drawdown.abs() - 0.04).abs() / 0.04).clip(0.0, 1.0)
    proximity_score = (1.0 + distance_to_high / 0.06).clip(0.0, 1.0)
    momentum_score = (one_day_return / 0.05).clip(0.0, 1.0)
    volume_score = (df["volume"] / volume_ma_10 / 2.0).clip(0.0, 1.0)
    df["score"] = (
        40.0 * proximity_score
        + 30.0 * pullback_quality
        + 20.0 * momentum_score
        + 10.0 * volume_score
    ).fillna(0.0).astype(float)

    return finalize_signals(df, buy_cond, sell_cond)
