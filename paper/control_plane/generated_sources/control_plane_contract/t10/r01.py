import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "main_flow_intensity_continuous_improvement",
    "hypothesis": "主力净流入占成交额的比例能够刻画资金流强度；强度连续改善且为正时，后续收益更可能走强，而强度转负时优势消失。",
    "sort_spec": {"column": "score", "ascending": False},
    "portfolio_num_j": 1,
    "portfolio_num_i": 10,
    "required_fields": ["trade_date", "main_net_inflow", "amount"],
    "universe_assumption": "A股日频可交易股票，主力净流入金额与成交额口径一致且成交额为正。",
    "validation": {
        "signal_timing": "仅使用当日及历史数据，信号在当日数据可用后生成。",
        "entry_rule": "资金流强度为正并连续三个交易日改善。",
        "exit_rule": "资金流强度转为负值。"
    },
    "expected_market_regimes": ["增量资金入场", "趋势上行", "资金流分化"]
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.sort_values("trade_date", kind="mergesort").copy()

    net_inflow = pd.to_numeric(df["main_net_inflow"], errors="coerce")
    amount = pd.to_numeric(df["amount"], errors="coerce")
    valid_amount = amount.where(amount > 0)
    df["flow_intensity"] = (net_inflow / valid_amount).replace([float("inf"), float("-inf")], pd.NA)
    df["score"] = df["flow_intensity"].fillna(0.0).astype(float)

    strength = df["flow_intensity"]
    buy_cond = (
        strength.gt(0)
        & strength.gt(strength.shift(1))
        & strength.shift(1).gt(strength.shift(2))
    ).fillna(False)
    sell_cond = strength.lt(0).fillna(False)

    return finalize_signals(df, buy_cond, sell_cond)
