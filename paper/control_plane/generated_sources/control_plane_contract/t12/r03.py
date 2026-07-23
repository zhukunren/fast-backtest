import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "synchronous_triple_acceleration",
    "hypothesis": "收益率、成交量与成交额同时加速通常反映价格动量获得增量交易活跃度确认；排除单日极端上涨可降低追逐短期过热股票的风险。",
    "sort_spec": {"column": "score", "ascending": False},
    "portfolio_num_j": 10,
    "portfolio_num_i": 0,
    "required_fields": ["trade_date", "close", "volume", "amount"],
    "universe_assumption": "输入数据已限定为可交易的A股日线研究股票池，并已完成复权口径统一。",
    "validation": "按交易日排序后，仅使用当日及历史数据计算一日变化率和加速度；回测时应检查涨跌停、停牌、成交成本及次日可成交性。",
    "expected_market_regimes": ["增量资金驱动的上升行情", "趋势扩散阶段", "成交活跃的结构性行情"],
}


def trade_function(df):
    data = preprocess_ohlcv(df)
    data = data.copy().sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    data["return_1d"] = pd.to_numeric(data["close"], errors="coerce").pct_change(fill_method=None)
    data = data.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    data["volume_growth_1d"] = pd.to_numeric(data["volume"], errors="coerce").pct_change(fill_method=None)
    data = data.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    data["amount_growth_1d"] = pd.to_numeric(data["amount"], errors="coerce").pct_change(fill_method=None)

    data = data.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    data["return_acceleration"] = data["return_1d"] - data["return_1d"].shift(1)
    data = data.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    data["volume_acceleration"] = data["volume_growth_1d"] - data["volume_growth_1d"].shift(1)
    data = data.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    data["amount_acceleration"] = data["amount_growth_1d"] - data["amount_growth_1d"].shift(1)

    data["score"] = (
        data["return_acceleration"].clip(-0.20, 0.20) * 5.0
        + data["volume_acceleration"].clip(-2.0, 2.0) * 0.25
        + data["amount_acceleration"].clip(-2.0, 2.0) * 0.25
    ).fillna(0.0)

    buy_cond = (
        data["return_1d"].between(0.0, 0.08, inclusive="right")
        & data["return_acceleration"].gt(0.0)
        & data["volume_growth_1d"].gt(0.0)
        & data["volume_acceleration"].gt(0.0)
        & data["amount_growth_1d"].gt(0.0)
        & data["amount_acceleration"].gt(0.0)
    ).fillna(False)

    sell_cond = (
        data["return_1d"].lt(0.0)
        | (data["return_acceleration"].le(0.0) & data["volume_acceleration"].le(0.0))
        | data["amount_acceleration"].le(0.0)
    ).fillna(False)

    return finalize_signals(data, buy_cond, sell_cond)
