import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "trend_with_stock_drawdown_filter",
    "hypothesis": "持续站上中期均线且接近近期高点的个股具有趋势延续性；当价格相对近期高点回撤过大或跌破趋势均线时退出，可降低个股趋势反转风险。",
    "sort_spec": [{"column": "score", "ascending": False}],
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "close"],
    "universe_assumption": "输入数据已限定为可研究的A股日频证券，并按单只证券分别调用本策略。",
    "validation": "检查所有滚动指标仅使用当日及历史数据，并对趋势窗口、最大回撤阈值和不同市场阶段进行样本外验证。",
    "expected_market_regimes": ["中期上升趋势", "震荡偏强", "趋势转弱初期"],
}


def trade_function(df):
    data = preprocess_ohlcv(df).copy()
    data = data.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    close = pd.to_numeric(data["close"], errors="coerce")
    ma_20 = close.rolling(window=20, min_periods=20).mean()
    ma_60 = close.rolling(window=60, min_periods=60).mean()
    high_60 = close.rolling(window=60, min_periods=20).max()
    drawdown_60 = close.div(high_60).sub(1.0)
    momentum_20 = close.pct_change(periods=20, fill_method=None)

    data["score"] = (
        close.div(ma_60).sub(1.0).fillna(0.0)
        + momentum_20.fillna(0.0)
        + drawdown_60.fillna(-1.0)
    ).astype(float)

    buy_cond = (
        (close > ma_20)
        & (ma_20 > ma_60)
        & (momentum_20 > 0.0)
        & (drawdown_60 >= -0.08)
    ).fillna(False)
    sell_cond = ((drawdown_60 <= -0.12) | (close < ma_20)).fillna(False)

    return finalize_signals(data, buy_cond, sell_cond)
