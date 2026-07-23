import pandas as pd

from strategy_utils import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "multi_horizon_return_drawdown_strength",
    "hypothesis": "多周期收益持续较高且同期回撤较小的股票具有更强的相对强弱特征，并可能在后续交易日延续其优势。",
    "sort_spec": {"column": "score", "ascending": False},
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "close"],
    "universe_assumption": "输入股票已通过基础可交易性、上市时间和流动性筛选，并使用同一交易日的 score 进行横截面排序。",
    "validation": "按交易日进行横截面分组回测，比较高低评分组合的未来收益、最大回撤、换手率及不同持有期表现，并计入涨跌停和交易成本约束。",
    "expected_market_regimes": ["趋势上涨", "结构性行情", "中低波动震荡"]
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.sort_values("trade_date", kind="mergesort").copy()

    close = pd.to_numeric(df["close"], errors="coerce")
    ret_20 = close.pct_change(periods=20, fill_method=None)
    ret_60 = close.pct_change(periods=60, fill_method=None)
    ret_120 = close.pct_change(periods=120, fill_method=None)

    peak_20 = close.rolling(window=20, min_periods=20).max()
    peak_60 = close.rolling(window=60, min_periods=60).max()
    peak_120 = close.rolling(window=120, min_periods=120).max()
    drawdown_20 = (close / peak_20 - 1.0).abs()
    drawdown_60 = (close / peak_60 - 1.0).abs()
    drawdown_120 = (close / peak_120 - 1.0).abs()

    raw_score = (
        0.45 * ret_20
        + 0.35 * ret_60
        + 0.20 * ret_120
        - 0.45 * drawdown_20
        - 0.35 * drawdown_60
        - 0.20 * drawdown_120
    )
    df["score"] = pd.to_numeric(raw_score, errors="coerce").replace(
        [float("inf"), float("-inf")], pd.NA
    ).fillna(0.0)

    history_ready = ret_120.notna() & peak_120.notna()
    buy_cond = (history_ready & (df["score"] > 0.0)).fillna(False)
    sell_cond = (history_ready & (df["score"] <= 0.0)).fillna(False)
    return finalize_signals(df, buy_cond, sell_cond)
