import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "short_term_oversold_reversal",
    "hypothesis": "A股个股连续下跌并出现缩量止跌或日内反转后，短期抛压可能暂时衰竭；价格通常向短期均线回归，接近均线时退出可捕捉均值回归。",
    "sort_spec": [
        {"field": "score", "ascending": False},
        {"field": "ts_code", "ascending": True},
    ],
    "portfolio_num_j": 5,
    "portfolio_num_i": 10,
    "required_fields": [
        "trade_date",
        "open",
        "high",
        "low",
        "close",
        "volume",
    ],
    "universe_assumption": "使用已完成基础可交易性过滤的A股日线股票池，并按单只股票的时间序列调用。",
    "validation": "按trade_date严格排序；买入信号仅使用当日及历史OHLCV，检查连续下跌、止跌形态和短期超跌距离；卖出信号检查价格是否恢复至5日均线附近。",
    "expected_market_regimes": [
        "震荡市中的短期急跌",
        "非系统性风险驱动的个股超跌",
        "流动性正常的均值回归阶段",
    ],
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.copy().sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    prev_close = df["close"].shift(1)
    daily_return = df["close"].pct_change()
    ma5 = df["close"].rolling(5, min_periods=5).mean()
    volume_ma5 = df["volume"].rolling(5, min_periods=5).mean()

    three_prior_declines = (
        (df["close"].shift(1) < df["close"].shift(2))
        & (df["close"].shift(2) < df["close"].shift(3))
        & (df["close"].shift(3) < df["close"].shift(4))
    )
    prior_three_day_return = df["close"].shift(1) / df["close"].shift(4) - 1.0
    intraday_range = (df["high"] - df["low"]).replace(0, pd.NA)
    close_location = (df["close"] - df["low"]) / intraday_range

    reversal_signal = (
        (df["close"] >= df["open"])
        & (df["close"] >= prev_close)
        & (close_location >= 0.65)
    )
    contraction_signal = (
        (daily_return >= -0.01)
        & (df["volume"] <= volume_ma5)
        & (close_location >= 0.55)
    )
    oversold = prior_three_day_return <= -0.06

    buy_cond = three_prior_declines & oversold & (reversal_signal | contraction_signal)
    sell_cond = (df["close"] >= ma5 * 0.995) | (daily_return <= -0.07)

    oversold_depth = (-prior_three_day_return).clip(lower=0.0, upper=0.20)
    stabilization_strength = close_location.fillna(0.0).clip(lower=0.0, upper=1.0)
    df["score"] = (
        oversold_depth * 100.0 + stabilization_strength * 5.0
    ).fillna(0.0).astype(float)

    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)
    return finalize_signals(df, buy_cond, sell_cond)
