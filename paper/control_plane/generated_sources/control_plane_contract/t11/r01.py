import pandas as pd

from strategy_helpers import preprocess_ohlcv, finalize_signals


STRATEGY_META = {
    "name": "volume_climax_reclaim_reversal",
    "hypothesis": "放量长阴反映集中抛压释放；若随后成交量收缩、波动企稳并收复事件阴线关键价格，短期反转概率上升。",
    "sort_spec": {"column": "score", "ascending": False},
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "open", "high", "low", "close", "volume"],
    "universe_assumption": "A股日频、已完成基础可交易性过滤且OHLCV为前复权一致口径的股票池。",
    "validation": "使用滚动样本外检验，按事件日分组检查未来5日和10日收益、最大回撤、换手率及不同阈值下的稳健性，并计入涨跌停和交易成本。",
    "expected_market_regimes": ["震荡市", "恐慌抛售后的修复阶段", "非持续单边下跌市场"]
}


def trade_function(df):
    data = preprocess_ohlcv(df)
    data = data.copy().sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    prev_close = data["close"].shift(1)
    daily_ret = data["close"].pct_change()
    body_ret = data["close"] / data["open"] - 1.0
    prior_volume_mean = data["volume"].rolling(20, min_periods=10).mean().shift(1)
    prior_range_mean = ((data["high"] - data["low"]) / prev_close).rolling(20, min_periods=10).mean().shift(1)

    long_bearish = (
        (daily_ret <= -0.05)
        & (body_ret <= -0.04)
        & (data["volume"] >= 1.8 * prior_volume_mean)
        & (((data["high"] - data["low"]) / prev_close) >= prior_range_mean)
    ).fillna(False)

    event_close = data["close"].where(long_bearish).shift(1).rolling(5, min_periods=1).max()
    event_low = data["low"].where(long_bearish).shift(1).rolling(5, min_periods=1).min()
    event_volume = data["volume"].where(long_bearish).shift(1).rolling(5, min_periods=1).max()
    event_recent = long_bearish.shift(1).rolling(5, min_periods=1).max().fillna(0).astype(bool)

    recent_low = data["low"].rolling(3, min_periods=3).min()
    recent_high = data["high"].rolling(3, min_periods=3).max()
    stable = ((recent_high / recent_low - 1.0) <= 0.06) & (recent_low >= event_low * 0.98)
    volume_contract = data["volume"].rolling(3, min_periods=2).mean() <= event_volume * 0.65
    reclaim = (data["close"] > event_close) & (data["close"] > data["open"]) & (daily_ret > 0)

    reclaim_strength = (data["close"] / event_close - 1.0).clip(lower=0.0, upper=0.10)
    contraction_strength = (1.0 - data["volume"] / event_volume).clip(lower=0.0, upper=1.0)
    stabilization_strength = (1.0 - (recent_high / recent_low - 1.0) / 0.06).clip(lower=0.0, upper=1.0)
    data["score"] = (
        50.0 * reclaim_strength.fillna(0.0)
        + 30.0 * contraction_strength.fillna(0.0)
        + 20.0 * stabilization_strength.fillna(0.0)
    ).astype(float)

    buy_cond = (event_recent & stable & volume_contract & reclaim).fillna(False)
    ma10 = data["close"].rolling(10, min_periods=5).mean()
    sell_cond = ((data["close"] < event_low * 0.97) | (data["close"] < ma10)).fillna(False)

    return finalize_signals(data, buy_cond, sell_cond)
