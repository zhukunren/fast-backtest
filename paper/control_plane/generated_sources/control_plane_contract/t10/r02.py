import pandas as pd

from strategy_utils import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "main_fund_flow_strength_improvement",
    "hypothesis": "主力净流入占成交额的比例可衡量资金流强度；强度连续改善且为正时，后续收益更可能走强，强度转负时该效应失效。",
    "sort_spec": {"column": "score", "ascending": False},
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "main_net_inflow", "amount"],
    "universe_assumption": "A股日频可交易股票，主力净流入金额与成交额口径一致，成交额大于零。",
    "validation": "按交易日截面排序并进行含交易成本的样本外回测，同时检验不同流动性分组和市场阶段下的稳定性。",
    "expected_market_regimes": ["增量资金入场", "趋势上行", "活跃震荡"]
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.copy().sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    net_inflow = pd.to_numeric(df["main_net_inflow"], errors="coerce")
    amount = pd.to_numeric(df["amount"], errors="coerce").replace(0, pd.NA)
    strength = (net_inflow / amount).astype("float64").fillna(0.0)

    previous_strength = strength.shift(1)
    two_days_ago_strength = strength.shift(2)
    buy_cond = (
        (strength > 0.0)
        & (strength > previous_strength)
        & (previous_strength > two_days_ago_strength)
    ).fillna(False)
    sell_cond = ((strength < 0.0) & (previous_strength >= 0.0)).fillna(False)

    df["score"] = strength
    return finalize_signals(df, buy_cond, sell_cond)
