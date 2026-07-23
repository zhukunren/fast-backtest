import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "volume_long_bear_recovery_reversal",
    "hypothesis": "放量长阴反映集中抛压；若随后成交量收缩、波动收敛且价格重新收复长阴关键价位，短期卖压可能衰竭并形成事件驱动反转。",
    "sort_spec": {"column": "score", "ascending": False},
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "open", "high", "low", "close", "volume"],
    "universe_assumption": "A股日频、已完成基础可交易性过滤且OHLCV口径一致的股票池。",
    "validation": "按trade_date逐日截面回测，信号于当日收盘后生成并在下一可交易日执行；检查事件数量、持有期收益、换手、滑点敏感性及不同阈值下的稳健性。",
    "expected_market_regimes": ["震荡市中的恐慌回撤", "上升趋势中的短期急跌", "流动性正常的超跌修复阶段"],
}


def trade_function(df):
    data = preprocess_ohlcv(df)
    data = data.sort_values("trade_date", kind="mergesort").copy()

    prev_close = data["close"].shift(1)
    daily_return = data["close"].div(prev_close).sub(1.0)
    candle_range = data["high"].sub(data["low"]).replace(0, pd.NA)
    bearish_body_ratio = data["open"].sub(data["close"]).div(candle_range)

    volume_baseline = data["volume"].shift(1).rolling(20, min_periods=10).median()
    range_baseline = candle_range.shift(1).rolling(20, min_periods=10).median()
    long_bear_event = (
        (daily_return <= -0.045)
        & (data["close"] < data["open"])
        & (bearish_body_ratio >= 0.60)
        & (data["volume"] >= volume_baseline * 1.80)
        & (candle_range >= range_baseline * 1.25)
    )

    event_volume = data["volume"].where(long_bear_event).rolling(8, min_periods=1).max()
    event_midpoint = (
        data["open"].add(data["close"]).mul(0.5).where(long_bear_event).rolling(8, min_periods=1).max()
    )
    event_low = data["low"].where(long_bear_event).rolling(8, min_periods=1).min()
    recent_event = long_bear_event.shift(1).rolling(7, min_periods=1).max().fillna(False).astype(bool)

    short_range = candle_range.div(prev_close)
    range_contraction = short_range.rolling(3, min_periods=3).mean() <= short_range.shift(1).rolling(10, min_periods=5).mean() * 0.75
    volume_contraction = data["volume"].rolling(3, min_periods=3).mean() <= event_volume * 0.65
    held_event_low = data["low"].rolling(3, min_periods=3).min() >= event_low * 0.985
    price_recovery = (data["close"] >= event_midpoint) & (data["close"] > data["open"])
    momentum_turn = data["close"].pct_change(3) > 0

    buy_cond = recent_event & volume_contraction & range_contraction & held_event_low & price_recovery & momentum_turn

    recovery_strength = data["close"].div(event_midpoint).sub(1.0)
    contraction_strength = pd.Series(1.0, index=data.index).sub(
        data["volume"].rolling(3, min_periods=3).mean().div(event_volume)
    )
    stability_strength = data["low"].rolling(3, min_periods=3).min().div(event_low).sub(1.0)
    data["score"] = (
        recovery_strength.mul(45.0)
        .add(contraction_strength.mul(3.0))
        .add(stability_strength.mul(20.0))
        .where(recent_event, 0.0)
        .replace([float("inf"), float("-inf")], 0.0)
        .fillna(0.0)
    )

    recent_support = data["low"].shift(1).rolling(5, min_periods=3).min()
    failed_recovery = (data["close"] < event_midpoint * 0.97) & (daily_return < 0)
    support_break = data["close"] < recent_support
    bearish_volume_return = (daily_return <= -0.03) & (data["volume"] > data["volume"].shift(1) * 1.25)
    sell_cond = support_break | failed_recovery | bearish_volume_return

    buy_cond = buy_cond.fillna(False).astype(bool)
    sell_cond = sell_cond.fillna(False).astype(bool)
    return finalize_signals(data, buy_cond, sell_cond)
