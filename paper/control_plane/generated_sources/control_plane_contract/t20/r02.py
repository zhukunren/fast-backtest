import pandas as pd

from strategy_helpers import preprocess_ohlcv, finalize_signals


STRATEGY_META = {
    "name": "a_share_explainable_trend_momentum_liquidity_volatility",
    "hypothesis": "中期上升趋势、正向动量和稳定流动性同时出现，且短期波动率未显著扩张时，股票后续日频收益更可能保持正向；任一核心条件恶化即触发对应退出。",
    "sort_spec": {"column": "score", "ascending": False},
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "universe_assumption": "已排除退市、长期停牌及基础数据异常股票；输入为未使用未来信息的A股日线面板。",
    "validation": "按交易日截面排序并采用下一交易日成交假设；检查未来函数、停牌和涨跌停约束，并分别报告趋势、震荡、高波动及流动性收缩阶段表现。",
    "expected_market_regimes": ["中期趋势上涨", "动量延续", "流动性稳定或改善", "低至中等波动率"],
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.sort_values(["trade_date", "stock_code"], kind="mergesort").copy()
    grouped = df.groupby("stock_code", sort=False, group_keys=False)

    df["strategy_ma20"] = grouped["close"].transform(
        lambda s: s.rolling(20, min_periods=20).mean()
    )
    df["strategy_ma60"] = grouped["close"].transform(
        lambda s: s.rolling(60, min_periods=60).mean()
    )
    df["strategy_ret20"] = grouped["close"].pct_change(20, fill_method=None)
    df["strategy_ret60"] = grouped["close"].pct_change(60, fill_method=None)
    df["strategy_daily_ret"] = grouped["close"].pct_change(1, fill_method=None)
    df["strategy_amount20"] = grouped["amount"].transform(
        lambda s: s.rolling(20, min_periods=20).mean()
    )
    df["strategy_vol20"] = df.groupby("stock_code", sort=False)[
        "strategy_daily_ret"
    ].transform(lambda s: s.rolling(20, min_periods=20).std())
    df["strategy_vol60"] = df.groupby("stock_code", sort=False)[
        "strategy_daily_ret"
    ].transform(lambda s: s.rolling(60, min_periods=60).std())

    trend_ok = (df["close"] > df["strategy_ma20"]) & (
        df["strategy_ma20"] > df["strategy_ma60"]
    )
    momentum_ok = (df["strategy_ret20"] > 0.03) & (
        df["strategy_ret60"] > df["strategy_ret20"]
    )
    liquidity_ok = (df["amount"] > 0) & (
        df["amount"] >= 0.8 * df["strategy_amount20"]
    )
    volatility_ok = (df["strategy_vol20"] > 0) & (
        df["strategy_vol20"] <= 1.2 * df["strategy_vol60"]
    )

    df["score"] = (
        trend_ok.astype(float) * 35.0
        + momentum_ok.astype(float) * 30.0
        + liquidity_ok.astype(float) * 20.0
        + volatility_ok.astype(float) * 15.0
    )

    buy_cond = (df["score"] >= 85.0) & (df["volume"] > 0)

    trend_exit = (df["close"] < df["strategy_ma20"]) | (
        df["strategy_ma20"] < df["strategy_ma60"]
    )
    momentum_exit = (df["strategy_ret20"] <= 0.0) | (df["strategy_ret60"] <= 0.0)
    liquidity_exit = (df["amount"] < 0.6 * df["strategy_amount20"]) | (
        df["volume"] <= 0
    )
    volatility_exit = df["strategy_vol20"] > 1.5 * df["strategy_vol60"]
    sell_cond = trend_exit | momentum_exit | liquidity_exit | volatility_exit

    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)
    return finalize_signals(df, buy_cond, sell_cond)
