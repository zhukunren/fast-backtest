import pandas as pd

from strategy_helpers import preprocess_ohlcv, finalize_signals


STRATEGY_META = {
    "name": "trend_momentum_liquidity_volatility_score",
    "hypothesis": "中期上升趋势与持续动量在充足流动性、适中波动率环境下更可能延续；趋势破坏、动量转弱、流动性恶化或波动率失控时退出。",
    "sort_spec": {"column": "score", "ascending": False},
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "open", "high", "low", "close", "volume"],
    "universe_assumption": "输入数据已限定为可研究的A股日线股票池，并按单只证券分别调用策略。",
    "validation": "按trade_date排序后仅使用当日及历史数据；建议进行固定日期截面、离线smoke、性能与热路径回归验证。",
    "expected_market_regimes": ["震荡上行", "趋势上涨", "流动性充足的结构性行情"]
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.sort_values("trade_date", kind="mergesort").copy()

    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    volume = df["volume"].astype(float)

    ma20 = close.rolling(20, min_periods=20).mean()
    ma60 = close.rolling(60, min_periods=60).mean()
    momentum20 = close.pct_change(20)
    returns = close.pct_change()
    volatility20 = returns.rolling(20, min_periods=20).std()
    volume20 = volume.rolling(20, min_periods=20).mean()
    range_ratio = (high - low).div(close.where(close.ne(0)))
    range20 = range_ratio.rolling(20, min_periods=20).mean()

    trend_ok = (close > ma20) & (ma20 > ma60)
    momentum_ok = momentum20.between(0.03, 0.30)
    liquidity_ok = (volume20 > 0) & (volume >= volume20 * 0.8)
    volatility_ok = volatility20.between(0.005, 0.04) & (range20 < 0.08)

    trend_score = ((close / ma20 - 1.0) * 10.0).clip(-1.0, 1.0)
    momentum_score = (momentum20 / 0.15).clip(-1.0, 1.0)
    liquidity_score = (volume / volume20 - 1.0).clip(-1.0, 1.0)
    volatility_score = (1.0 - volatility20 / 0.04).clip(-1.0, 1.0)

    df["score"] = (
        0.35 * trend_score
        + 0.30 * momentum_score
        + 0.20 * liquidity_score
        + 0.15 * volatility_score
    ).fillna(0.0)

    buy_cond = (
        trend_ok
        & momentum_ok
        & liquidity_ok
        & volatility_ok
        & (df["score"] >= 0.25)
    ).fillna(False)

    trend_exit = (close < ma20) | (ma20 < ma60)
    momentum_exit = momentum20 < 0.0
    liquidity_exit = volume < volume20 * 0.5
    volatility_exit = (volatility20 > 0.05) | (range20 > 0.10)
    sell_cond = (
        trend_exit | momentum_exit | liquidity_exit | volatility_exit
    ).fillna(False)

    return finalize_signals(df, buy_cond, sell_cond)
