import pandas as pd

from strategy_helpers import preprocess_ohlcv, finalize_signals


STRATEGY_META = {
    "name": "volume_bearish_reclaim_reversal",
    "hypothesis": "放量长阴反映集中抛压；若随后成交量收缩、波动企稳并收复长阴开盘价，短期供给可能衰竭并形成事件驱动反转。",
    "sort_spec": {"column": "score", "ascending": False},
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "open", "high", "low", "close", "volume"],
    "universe_assumption": "A股日频、正常交易且OHLCV完整的股票池；停牌、涨跌停和可交易性约束由上游组合执行层处理。",
    "validation": "按trade_date严格排序，使用固定日期切片核对事件窗口，并对长阴阈值、放量倍数、收复窗口和止损阈值进行滚动样本外检验。",
    "expected_market_regimes": ["震荡市中的恐慌错杀", "调整末期的抛压衰竭", "流动性稳定的结构性反弹阶段"]
}


def trade_function(df):
    data = preprocess_ohlcv(df).copy()
    data = data.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    prev_close = data["close"].shift(1)
    daily_return = data["close"].div(prev_close).sub(1.0)
    candle_range = data["high"].sub(data["low"]).clip(lower=1e-12)
    bearish_body = data["open"].sub(data["close"]).clip(lower=0.0)
    body_ratio = bearish_body.div(candle_range)

    prior_volume_mean = data["volume"].shift(1).rolling(20, min_periods=10).mean()
    volume_ratio = data["volume"].div(prior_volume_mean.replace(0.0, pd.NA))
    long_bearish_event = (
        daily_return.le(-0.05)
        & body_ratio.ge(0.60)
        & volume_ratio.ge(1.80)
    ).fillna(False)

    eligible_event = long_bearish_event.shift(2).fillna(False)
    recent_event = eligible_event.rolling(7, min_periods=1).max().astype(bool)
    event_open = data["open"].where(long_bearish_event).shift(2).rolling(7, min_periods=1).max()
    event_low = data["low"].where(long_bearish_event).shift(2).rolling(7, min_periods=1).min()
    event_drop = daily_return.abs().where(long_bearish_event).shift(2).rolling(7, min_periods=1).max()
    event_volume_ratio = volume_ratio.where(long_bearish_event).shift(2).rolling(7, min_periods=1).max()

    prior_volume_5 = data["volume"].shift(1).rolling(5, min_periods=3).mean()
    prior_range_5 = candle_range.shift(1).rolling(5, min_periods=3).mean()
    close_ma_5 = data["close"].rolling(5, min_periods=5).mean()

    volume_contracts = data["volume"].le(prior_volume_5.mul(0.75))
    range_stabilizes = candle_range.le(prior_range_5.mul(0.85))
    holds_event_low = data["low"].ge(event_low.mul(0.99))
    price_reclaims = data["close"].ge(event_open) & data["close"].gt(data["open"])
    trend_confirms = data["close"].ge(close_ma_5)

    buy_cond = (
        recent_event
        & volume_contracts
        & range_stabilizes
        & holds_event_low
        & price_reclaims
        & trend_confirms
    ).fillna(False)

    recovery_strength = data["close"].div(event_open).sub(1.0).clip(-0.10, 0.10).add(0.10).mul(5.0)
    contraction_strength = prior_volume_5.div(data["volume"].replace(0.0, pd.NA)).sub(1.0).clip(0.0, 1.0)
    event_strength = event_drop.clip(0.0, 0.12).div(0.12).mul(0.5)
    volume_event_strength = event_volume_ratio.sub(1.0).clip(0.0, 2.0).div(2.0).mul(0.5)
    data["score"] = (
        recovery_strength.mul(0.40)
        .add(contraction_strength.mul(0.25))
        .add(event_strength.mul(0.20))
        .add(volume_event_strength.mul(0.15))
        .where(recent_event, 0.0)
        .fillna(0.0)
        .astype(float)
    )

    breakdown = data["close"].lt(event_low.mul(0.98))
    failed_reclaim = data["close"].lt(event_open) & daily_return.lt(-0.02)
    take_profit = data["close"].ge(event_open.mul(1.12))
    sell_cond = (recent_event & (breakdown | failed_reclaim | take_profit)).fillna(False)

    return finalize_signals(data, buy_cond, sell_cond)
