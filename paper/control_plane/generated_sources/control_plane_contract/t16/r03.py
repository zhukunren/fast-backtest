import pandas as pd

from strategy_utils import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "narrow_range_close_breakout",
    "hypothesis": "窄幅横盘压缩后，收盘价有效突破前期区间上沿，短期内更可能延续上涨；若收盘价重新跌回突破位，则视为失败突破并退出。",
    "sort_spec": [{"field": "score", "ascending": False}],
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "open", "high", "low", "close", "volume"],
    "universe_assumption": "A股日频、已完成基础可交易性过滤且OHLCV数据连续可用的股票池。",
    "validation": "按交易日排序，所有区间统计仅使用当日以前数据；检查突破后1至5个交易日跌回突破位的退出表现，并与不同横盘窗口和宽度阈值进行稳健性对比。",
    "expected_market_regimes": ["震荡转趋势", "风险偏好改善", "中低波动后扩张"],
}


def trade_function(df):
    data = preprocess_ohlcv(df)
    data = data.copy().sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    lookback = 20
    prior_high = data["high"].shift(1).rolling(lookback, min_periods=lookback).max()
    prior_low = data["low"].shift(1).rolling(lookback, min_periods=lookback).min()
    prior_volume = data["volume"].shift(1).rolling(lookback, min_periods=lookback).mean()
    prior_close = data["close"].shift(1)

    safe_low = prior_low.where(prior_low > 0)
    range_width = (prior_high - prior_low) / safe_low
    volume_ratio = data["volume"] / prior_volume.where(prior_volume > 0)
    breakout_strength = (data["close"] - prior_high) / prior_high.where(prior_high > 0)

    buy_cond = (
        range_width.le(0.08)
        & data["close"].gt(prior_high)
        & prior_close.le(prior_high)
        & volume_ratio.ge(1.2)
    ).fillna(False)

    breakout_level = prior_high.where(buy_cond).ffill()
    row_number = pd.Series(range(len(data)), index=data.index, dtype="float64")
    breakout_row = row_number.where(buy_cond).ffill()
    bars_after_breakout = row_number - breakout_row
    sell_cond = (
        breakout_level.notna()
        & bars_after_breakout.between(1, 5)
        & data["close"].lt(breakout_level)
    ).fillna(False)

    width_quality = (0.08 - range_width).clip(lower=0) / 0.08
    data["score"] = (
        0.45 * width_quality.fillna(0)
        + 0.35 * breakout_strength.clip(lower=0, upper=0.10).fillna(0) / 0.10
        + 0.20 * (volume_ratio - 1).clip(lower=0, upper=2).fillna(0) / 2
    ).astype(float)

    return finalize_signals(data, buy_cond, sell_cond)
