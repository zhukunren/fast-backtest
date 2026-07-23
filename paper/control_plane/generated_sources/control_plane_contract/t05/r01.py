import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "mid_trend_low_volatility",
    "hypothesis": "中期上涨趋势中，近期波动率较低的股票通常具有更稳定的趋势延续性；当价格跌破中期均线或均线斜率转负时退出。",
    "sort_spec": {"column": "score", "ascending": False},
    "portfolio_num_j": 20,
    "portfolio_num_i": 10,
    "required_fields": ["trade_date", "close"],
    "universe_assumption": "输入数据已完成基础股票池过滤，并按单只股票提供连续的A股日线数据。",
    "validation": "使用滚动或步进样本外回测，检验不同市场阶段的收益、回撤、换手率及参数稳定性，并纳入A股交易成本和涨跌停约束。",
    "expected_market_regimes": ["中期震荡上行", "结构性牛市", "低波动趋势市"],
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.copy().sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    close = pd.to_numeric(df["close"], errors="coerce")
    ret_1d = close.pct_change()
    ma_20 = close.rolling(20, min_periods=20).mean()
    ma_60 = close.rolling(60, min_periods=60).mean()
    volatility_20 = ret_1d.rolling(20, min_periods=20).std()
    ma_20_prev_5 = ma_20.shift(5)

    trend_strength = close.div(ma_60).sub(1.0)
    low_volatility_score = volatility_20.rsub(1.0)
    df["score"] = (trend_strength * 100.0 + low_volatility_score).replace([float("inf"), float("-inf")], pd.NA).fillna(0.0)

    buy_cond = (
        (close > ma_20)
        & (ma_20 > ma_60)
        & (ma_20 > ma_20_prev_5)
        & volatility_20.notna()
    ).fillna(False)
    sell_cond = ((close < ma_20) | (ma_20 < ma_20_prev_5)).fillna(False)

    return finalize_signals(df, buy_cond, sell_cond)
