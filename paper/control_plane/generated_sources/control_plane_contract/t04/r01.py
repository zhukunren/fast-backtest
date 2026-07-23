import pandas as pd

from strategy_helpers import preprocess_ohlcv, finalize_signals


STRATEGY_META = {
    "name": "price_volume_momentum_liquidity_filter",
    "hypothesis": "价格上涨且成交量同步扩张的股票具有短期动量，而持续较高的成交额可降低流动性不足带来的冲击成本与信号失真。",
    "sort_spec": [{"column": "score", "ascending": False}],
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "close", "volume", "amount"],
    "universe_assumption": "A股日频、可交易且输入数据已完成基础股票池过滤；成交额单位为人民币元。",
    "validation": [
        "按交易日排序后计算全部时序特征",
        "检查20日价格动量、5日量能扩张和20日平均成交额阈值",
        "回测中纳入涨跌停、停牌及交易成本约束"
    ],
    "expected_market_regimes": ["趋势上行", "风险偏好改善", "成交活跃的结构性行情"]
}


def trade_function(df):
    data = preprocess_ohlcv(df).copy()
    data = data.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    data["price_momentum_20d"] = data["close"].pct_change(periods=20, fill_method=None)
    data["volume_ma_5d"] = data["volume"].rolling(window=5, min_periods=5).mean()
    data["volume_ma_20d"] = data["volume"].rolling(window=20, min_periods=20).mean()
    data["amount_ma_20d"] = data["amount"].rolling(window=20, min_periods=20).mean()
    data["volume_expansion"] = data["volume_ma_5d"] / data["volume_ma_20d"].replace(0, pd.NA)
    data["score"] = (
        data["price_momentum_20d"].fillna(0.0)
        * data["volume_expansion"].fillna(0.0)
        * (data["amount_ma_20d"].fillna(0.0) / 100000000.0).clip(upper=5.0)
    ).astype(float)

    buy_cond = (
        (data["price_momentum_20d"] > 0.05)
        & (data["volume_expansion"] > 1.10)
        & (data["amount_ma_20d"] >= 50000000.0)
    ).fillna(False)
    sell_cond = (
        (data["price_momentum_20d"] <= 0.0)
        | (data["volume_expansion"] < 0.80)
        | (data["amount_ma_20d"] < 50000000.0)
    ).fillna(False)

    return finalize_signals(data, buy_cond, sell_cond)
