import pandas as pd

from strategy_helpers import preprocess_ohlcv, finalize_signals


STRATEGY_META = {
    "name": "interpretable_trend_momentum_liquidity_volatility",
    "hypothesis": "中期上升趋势、正向动量和充足流动性共同出现且波动率受控时，股票后续收益更可能延续；任一核心条件恶化时退出。",
    "sort_spec": [{"field": "score", "ascending": False}],
    "portfolio_num_j": 1,
    "portfolio_num_i": 20,
    "required_fields": ["trade_date", "close", "volume"],
    "universe_assumption": "输入数据已限定为可交易A股日线，且每个输入数据框代表单只股票的连续历史。",
    "validation": "按交易日截面比较高低评分组合，并分别检验趋势跌破、动量转负、流动性衰减和波动率上升退出条件；回测需计入涨跌停、停牌、成交约束及交易成本。",
    "expected_market_regimes": ["趋势上行", "震荡偏强", "流动性充足"],
}


def trade_function(df):
    df = preprocess_ohlcv(df).copy()
    df = df.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    close = pd.to_numeric(df["close"], errors="coerce")
    volume = pd.to_numeric(df["volume"], errors="coerce")

    ma20 = close.rolling(20, min_periods=20).mean()
    ma60 = close.rolling(60, min_periods=60).mean()
    momentum20 = close.pct_change(20, fill_method=None)
    volume20 = volume.rolling(20, min_periods=20).mean()
    volume60 = volume.rolling(60, min_periods=60).mean()
    daily_return = close.pct_change(fill_method=None)
    volatility20 = daily_return.rolling(20, min_periods=20).std()

    trend_score = ((close > ma20) & (ma20 > ma60)).astype(float)
    momentum_score = momentum20.clip(lower=0.0, upper=0.20).div(0.20).fillna(0.0)
    liquidity_score = volume20.div(volume60.replace(0, pd.NA)).clip(lower=0.0, upper=1.5).div(1.5).fillna(0.0)
    volatility_score = (1.0 - volatility20.clip(lower=0.01, upper=0.05).sub(0.01).div(0.04)).fillna(0.0)

    df["score"] = (
        35.0 * trend_score
        + 30.0 * momentum_score
        + 20.0 * liquidity_score
        + 15.0 * volatility_score
    ).astype(float)

    buy_cond = (
        (df["score"] >= 65.0)
        & (close > ma20)
        & (momentum20 > 0.0)
        & (volume20 >= 0.8 * volume60)
        & (volatility20 <= 0.05)
    )

    trend_exit = close < ma20
    momentum_exit = momentum20 < 0.0
    liquidity_exit = volume20 < 0.6 * volume60
    volatility_exit = volatility20 > 0.06
    sell_cond = trend_exit | momentum_exit | liquidity_exit | volatility_exit

    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)
    return finalize_signals(df, buy_cond, sell_cond)
