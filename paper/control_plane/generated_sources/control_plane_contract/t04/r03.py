import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "price_volume_momentum_liquidity_filter",
    "hypothesis": "价格上涨且成交量同步扩张反映较强的短期动量，过滤低成交额股票可降低流动性与冲击成本风险。",
    "sort_spec": [{"column": "score", "ascending": False}],
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "close", "volume", "amount"],
    "universe_assumption": "输入数据已完成基础A股可交易性筛选，成交额单位为人民币元。",
    "validation": {
        "method": "按交易日进行截面排序并使用下一交易日执行，检查换手率、成交额覆盖和交易成本敏感性。",
        "key_checks": ["无未来数据引用", "低成交额过滤有效", "价格与成交量动量同时成立", "包含交易成本后的稳健性"]
    },
    "expected_market_regimes": ["趋势上行", "成交活跃", "风险偏好改善"]
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.sort_values("trade_date", kind="mergesort").copy()

    price_return_5 = df["close"].pct_change(5)
    price_return_20 = df["close"].pct_change(20)
    close_ma_20 = df["close"].rolling(20, min_periods=20).mean()
    volume_ma_5 = df["volume"].rolling(5, min_periods=5).mean()
    volume_ma_20 = df["volume"].rolling(20, min_periods=20).mean()
    amount_ma_20 = df["amount"].rolling(20, min_periods=20).mean()
    previous_close = df["close"].shift(1)
    previous_volume = df["volume"].shift(1)

    volume_ratio = volume_ma_5.div(volume_ma_20.where(volume_ma_20.gt(0)))
    df["score"] = (
        price_return_5.mul(100.0)
        + price_return_20.mul(30.0)
        + volume_ratio.sub(1.0).mul(10.0)
    ).replace([float("inf"), float("-inf")], pd.NA).fillna(0.0).astype(float)

    buy_cond = (
        price_return_5.gt(0)
        & price_return_20.gt(0)
        & df["close"].gt(close_ma_20)
        & df["close"].gt(previous_close)
        & df["volume"].gt(previous_volume)
        & volume_ratio.gt(1.0)
        & amount_ma_20.ge(20_000_000)
    ).fillna(False)

    sell_cond = (
        price_return_5.le(0)
        | df["close"].lt(close_ma_20)
        | volume_ratio.lt(0.8)
    ).fillna(False)

    return finalize_signals(df, buy_cond, sell_cond)
