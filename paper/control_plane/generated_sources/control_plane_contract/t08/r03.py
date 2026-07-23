import pandas as pd

from strategy_helpers import preprocess_ohlcv, finalize_signals


STRATEGY_META = {
    "name": "multi_horizon_momentum_reversal_penalty",
    "hypothesis": "组合5日、20日和60日收益率可识别持续性趋势，而短期收益方向与中长期趋势相反时降低评分，可减少追逐正在反转的动量。",
    "sort_spec": {"column": "score", "ascending": False},
    "portfolio_num_j": 5,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "open", "high", "low", "close", "volume"],
    "universe_assumption": "输入数据为单只证券的按日OHLCV历史；组合构建阶段在同一交易日按score降序比较可交易A股。",
    "validation": {
        "method": "按交易日滚动回测并与等权基准比较，同时检查分层收益、换手率、最大回撤及不同市场阶段的稳定性。",
        "lookahead_check": "全部收益率仅由当前及历史收盘价计算，不使用未来数据。"
    },
    "expected_market_regimes": ["中期趋势延续", "多周期动量一致", "低至中等反转频率"]
}


def trade_function(df):
    data = preprocess_ohlcv(df.copy())
    data = data.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    ret_5 = data["close"].pct_change(periods=5, fill_method=None)
    ret_20 = data["close"].pct_change(periods=20, fill_method=None)
    ret_60 = data["close"].pct_change(periods=60, fill_method=None)

    medium_long_trend = 0.45 * ret_20 + 0.55 * ret_60
    reversal_penalty = ret_5.abs().where(ret_5 * medium_long_trend < 0, 0.0)
    data["score"] = (
        0.25 * ret_5 + 0.35 * ret_20 + 0.40 * ret_60 - 0.50 * reversal_penalty
    ).fillna(0.0).astype(float)

    buy_cond = (
        (data["score"] > 0.0) & (ret_20 > 0.0) & (ret_60 > 0.0)
    ).fillna(False)
    sell_cond = (
        (data["score"] <= 0.0) | (ret_20 < 0.0) | (ret_60 < 0.0)
    ).fillna(False)

    return finalize_signals(data, buy_cond, sell_cond)
