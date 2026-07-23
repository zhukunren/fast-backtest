import pandas as pd

from strategy_utils import preprocess_ohlcv, finalize_signals


STRATEGY_META = {
    "name": "short_term_oversold_reversal",
    "hypothesis": "A股在连续下跌并偏离短期均线后，若出现价格止跌信号，短期内更可能向均线回归。",
    "sort_spec": [{"field": "score", "ascending": False}],
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "open", "high", "low", "close", "volume"],
    "universe_assumption": "使用已完成基础可交易性过滤的A股日线股票池。",
    "validation": "按trade_date顺序验证信号，并检查连续下跌、止跌确认及均线回归退出条件。",
    "expected_market_regimes": ["震荡市", "温和修复市", "非单边下跌阶段"],
}


def trade_function(df):
    work = preprocess_ohlcv(df.copy())
    work = work.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    close = work["close"]
    daily_return = close.pct_change()
    previous_close = close.shift(1)
    previous_low = work["low"].shift(1)
    ma5 = close.rolling(window=5, min_periods=5).mean()
    ma10 = close.rolling(window=10, min_periods=10).mean()

    three_prior_declines = (
        daily_return.shift(1).lt(0)
        & daily_return.shift(2).lt(0)
        & daily_return.shift(3).lt(0)
    )
    oversold = close.le(ma10 * 0.96)
    stabilization = (
        close.ge(previous_close)
        & work["close"].ge(work["open"])
        & work["low"].ge(previous_low * 0.995)
        & work["volume"].gt(0)
    )

    buy_cond = (three_prior_declines & oversold & stabilization).fillna(False)

    previous_ma5 = ma5.shift(1)
    recovery_to_ma5 = (
        close.ge(ma5 * 0.995)
        & previous_close.lt(previous_ma5 * 0.995)
    )
    sell_cond = (recovery_to_ma5 & ~buy_cond).fillna(False)

    oversold_depth = ((ma10 - close) / ma10).clip(lower=0)
    prior_decline = -(
        daily_return.shift(1).fillna(0)
        + daily_return.shift(2).fillna(0)
        + daily_return.shift(3).fillna(0)
    )
    stabilization_strength = ((close - previous_close) / previous_close).clip(lower=0)
    work["score"] = (
        oversold_depth * 0.50
        + prior_decline.clip(lower=0) * 0.35
        + stabilization_strength.fillna(0) * 0.15
    ).fillna(0.0).astype(float)

    return finalize_signals(work, buy_cond, sell_cond)
