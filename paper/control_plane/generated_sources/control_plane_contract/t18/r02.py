import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "volume_expansion_early_start",
    "hypothesis": "成交量相对过去一个月突然放大、价格刚突破短期均线且近期涨幅仍有限时，可能处于资金介入后的早期启动阶段。",
    "sort_spec": {"column": "score", "ascending": False},
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "open", "high", "low", "close", "volume"],
    "universe_assumption": "A股日频、已完成基础可交易性过滤的股票池；输入数据按单只证券提供。",
    "validation": "按交易日排序，使用仅含当日及历史数据的滚动窗口；建议分年度和市场状态检验收益、换手、回撤及成交容量。",
    "expected_market_regimes": ["震荡转强", "风险偏好回升", "个股放量启动"],
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.copy().sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    past_volume_mean = df["volume"].shift(1).rolling(20, min_periods=10).mean()
    volume_ratio = df["volume"].div(past_volume_mean.where(past_volume_mean.gt(0)))
    close_ma5 = df["close"].rolling(5, min_periods=5).mean()
    close_ma20 = df["close"].rolling(20, min_periods=10).mean()
    return_1d = df["close"].pct_change(1)
    return_5d = df["close"].pct_change(5)
    prior_high_20 = df["high"].shift(1).rolling(20, min_periods=10).max()

    early_price = return_1d.between(-0.01, 0.04) & return_5d.between(-0.03, 0.10)
    trend_start = (df["close"] > close_ma5) & (close_ma5 >= close_ma20)
    near_breakout = df["close"] >= prior_high_20.mul(0.97)
    liquid_bar = (df["volume"] > 0) & (df["close"] > 0)

    df["score"] = (
        volume_ratio.clip(lower=0, upper=5).fillna(0) * 45
        + return_5d.clip(lower=-0.03, upper=0.10).add(0.03).fillna(0) * 250
        + trend_start.astype(float) * 15
        + near_breakout.astype(float) * 10
    ).astype(float)

    buy_cond = (
        volume_ratio.ge(1.8)
        & volume_ratio.le(5.0)
        & early_price
        & trend_start
        & near_breakout
        & liquid_bar
    ).fillna(False)

    sell_cond = (
        (df["close"] < close_ma5)
        | return_1d.lt(-0.05)
        | return_5d.gt(0.22)
    ).fillna(False)

    return finalize_signals(df, buy_cond, sell_cond)
