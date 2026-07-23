import pandas as pd

from strategy_utils import preprocess_ohlcv, finalize_signals


STRATEGY_META = {
    "name": "gap_down_fast_reclaim",
    "hypothesis": "向下跳空后在三个交易日内重新站上跳空前收盘价，表明抛压被快速吸收；收复确认后持有，并在收盘价再次跌破该价格时退出。",
    "sort_spec": {"column": "score", "ascending": False},
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "open", "high", "low", "close", "volume"],
    "universe_assumption": "A股日线数据，已完成基础可交易性与复权口径处理，每个输入数据框对应一只股票。",
    "validation": "验证跳空及收复判定仅使用当日和历史数据，并按交易日期切片检查买入后的再次跌破退出行为。",
    "expected_market_regimes": ["震荡修复", "超跌反弹", "上升趋势中的短期恐慌"]
}


def trade_function(df):
    data = preprocess_ohlcv(df).copy()
    data = data.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    prev_close = data["close"].shift(1)
    gap_down = data["open"] <= prev_close * 0.97

    gap_level = prev_close.where(gap_down).ffill(limit=3)
    gap_open = data["open"].where(gap_down).ffill(limit=3)
    prior_close = data["close"].shift(1)
    prior_gap_level = gap_level.shift(1)

    reclaimed = data["close"] >= gap_level
    first_reclaim = gap_down | (prior_close < prior_gap_level)
    buy_cond = (gap_level.notna() & reclaimed & first_reclaim).fillna(False)

    active_level = gap_level.where(buy_cond).ffill()
    prior_active_level = active_level.shift(1)
    sell_cond = (
        active_level.notna()
        & (data["close"] < active_level)
        & (prior_close >= prior_active_level)
    ).fillna(False)

    gap_depth = ((gap_level - gap_open) / gap_level).clip(lower=0)
    reclaim_strength = ((data["close"] - gap_level) / gap_level).clip(lower=0)
    data["score"] = (100.0 * (gap_depth + reclaim_strength)).where(buy_cond, 0.0).fillna(0.0)

    return finalize_signals(data, buy_cond, sell_cond)
