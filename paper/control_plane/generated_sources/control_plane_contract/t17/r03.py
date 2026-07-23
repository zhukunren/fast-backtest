import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "multi_period_return_drawdown_strength",
    "hypothesis": "多周期收益较高且相对近期峰值回撤较小的股票具有更强的后续相对表现。",
    "sort_spec": {"column": "relative_strength_score", "ascending": False},
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "open", "high", "low", "close", "volume"],
    "universe_assumption": "输入数据已完成A股基础股票池过滤，评分用于同一交易日的横截面降序选择。",
    "validation": "按交易日进行滚动样本外验证，并检查不同市场阶段的收益、最大回撤、换手率和分层单调性。",
    "expected_market_regimes": ["趋势上涨", "结构性行情", "震荡分化"],
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.copy().sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    close = pd.to_numeric(df["close"], errors="coerce")
    ret_20 = close.pct_change(20, fill_method=None)
    ret_60 = close.pct_change(60, fill_method=None)
    ret_120 = close.pct_change(120, fill_method=None)
    peak_20 = close.rolling(20, min_periods=20).max()
    peak_60 = close.rolling(60, min_periods=60).max()
    peak_120 = close.rolling(120, min_periods=120).max()
    drawdown_20 = (close / peak_20 - 1.0).clip(upper=0.0)
    drawdown_60 = (close / peak_60 - 1.0).clip(upper=0.0)
    drawdown_120 = (close / peak_120 - 1.0).clip(upper=0.0)

    df["relative_strength_score"] = (
        0.50 * ret_20
        + 0.30 * ret_60
        + 0.20 * ret_120
        + 0.50 * drawdown_20
        + 0.30 * drawdown_60
        + 0.20 * drawdown_120
    ).fillna(0.0)

    buy_cond = ((ret_20 > 0.0) & (ret_60 > 0.0) & (df["relative_strength_score"] > 0.0)).fillna(False)
    sell_cond = ((ret_20 < 0.0) | (df["relative_strength_score"] < 0.0)).fillna(False)
    return finalize_signals(df, buy_cond, sell_cond)
