import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "narrow_range_close_breakout",
    "hypothesis": "窄幅横盘压缩后，收盘价有效突破区间上沿通常反映买方力量增强；若收盘重新跌回突破位下方，则视为失败突破并退出。",
    "sort_spec": ["trade_date"],
    "portfolio_num_j": 5,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "open", "high", "low", "close", "volume"],
    "universe_assumption": "输入数据为单只正常交易的A股日线，已完成基础可交易性过滤。",
    "validation": "按交易日顺序验证20日横盘区间、收盘突破确认及跌回突破位的失败退出，并检查不同横盘宽度阈值下的稳健性。",
    "expected_market_regimes": ["震荡后转强", "中低波动上升行情", "流动性正常的结构性行情"],
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.copy().sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    lookback = 20
    prior_high = df["high"].shift(1).rolling(lookback, min_periods=lookback).max()
    prior_low = df["low"].shift(1).rolling(lookback, min_periods=lookback).min()
    prior_volume = df["volume"].shift(1).rolling(lookback, min_periods=lookback).mean()

    range_width = (prior_high - prior_low) / prior_low.where(prior_low > 0)
    breakout_strength = (df["close"] / prior_high - 1.0).clip(lower=0.0)
    volume_ratio = df["volume"] / prior_volume.where(prior_volume > 0)

    buy_cond = (
        range_width.le(0.08)
        & df["close"].gt(prior_high)
        & df["close"].gt(df["open"])
        & volume_ratio.ge(1.10)
    ).fillna(False)

    breakout_level = prior_high.where(buy_cond).ffill()
    previous_close = df["close"].shift(1)
    previous_level = breakout_level.shift(1)
    sell_cond = (
        breakout_level.notna()
        & df["close"].lt(breakout_level)
        & previous_close.ge(previous_level)
    ).fillna(False)

    tightness = (1.0 - range_width / 0.08).clip(lower=0.0, upper=1.0)
    df["score"] = (
        0.45 * tightness.fillna(0.0)
        + 0.35 * (breakout_strength / 0.03).clip(upper=1.0).fillna(0.0)
        + 0.20 * (volume_ratio / 2.0).clip(upper=1.0).fillna(0.0)
    ).astype(float)

    return finalize_signals(df, buy_cond, sell_cond)
