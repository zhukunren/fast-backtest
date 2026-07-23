import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "main_fund_flow_strength_improvement",
    "hypothesis": "主力净流入金额相对于成交额的比例能够刻画资金流强度；强度连续改善且转正时，后续收益更可能走强，而强度转负时该信号失效。",
    "sort_spec": {
        "column": "capital_flow_strength_score",
        "ascending": False,
    },
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": [
        "trade_date",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
        "main_net_inflow",
    ],
    "universe_assumption": "A股日频可交易股票；成交额为正，主力净流入金额与成交额单位一致。",
    "validation": "按交易日排序后，以当日及过去两日验证资金流强度连续改善；回测需计入涨跌停、停牌、交易费用和幸存者偏差。",
    "expected_market_regimes": [
        "增量资金驱动的趋势行情",
        "行业或个股资金持续流入阶段",
        "震荡市中的资金流向分化阶段",
    ],
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.sort_values("trade_date", kind="mergesort").copy()

    amount = pd.to_numeric(df["amount"], errors="coerce")
    main_net_inflow = pd.to_numeric(df["main_net_inflow"], errors="coerce")
    strength = main_net_inflow.div(amount.where(amount > 0))
    df["capital_flow_strength_score"] = strength.replace(
        [float("inf"), float("-inf")], pd.NA
    ).fillna(0.0).astype(float)

    df = df.sort_values("trade_date", kind="mergesort")
    strength_lag_1 = df["capital_flow_strength_score"].shift(1)
    df = df.sort_values("trade_date", kind="mergesort")
    strength_lag_2 = df["capital_flow_strength_score"].shift(2)

    buy_cond = (
        (df["capital_flow_strength_score"] > 0)
        & (df["capital_flow_strength_score"] > strength_lag_1)
        & (strength_lag_1 > strength_lag_2)
    ).fillna(False)
    sell_cond = (df["capital_flow_strength_score"] < 0).fillna(False)

    return finalize_signals(df, buy_cond, sell_cond)
