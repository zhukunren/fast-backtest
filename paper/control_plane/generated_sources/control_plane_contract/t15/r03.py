import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "ema_price_position_confirmed_cross",
    "hypothesis": "短期指数平滑均线上穿长期均线且价格连续两日位于短期均线上方时，趋势更可能成立；连续两日反向确认用于降低单日噪声触发。",
    "sort_spec": {"column": "score", "ascending": False},
    "portfolio_num_j": 5,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "close"],
    "universe_assumption": "输入数据已限定为可研究的A股日频标的，每个标的内部按trade_date形成连续观测。",
    "validation": "检查所有信号仅依赖当日及历史数据，并对EMA周期、两日确认规则和不同市场阶段进行样本外稳健性测试。",
    "expected_market_regimes": ["趋势上行", "趋势下行", "震荡转趋势"],
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.sort_values("trade_date", kind="mergesort").copy()

    df["ema_fast"] = df["close"].ewm(span=8, adjust=False, min_periods=8).mean()
    df["ema_slow"] = df["close"].ewm(span=21, adjust=False, min_periods=21).mean()

    bullish = (df["ema_fast"] > df["ema_slow"]) & (df["close"] > df["ema_fast"])
    bearish = (df["ema_fast"] < df["ema_slow"]) & (df["close"] < df["ema_fast"])

    buy_cond = bullish & bullish.shift(1, fill_value=False) & ~bullish.shift(2, fill_value=False)
    sell_cond = bearish & bearish.shift(1, fill_value=False) & ~bearish.shift(2, fill_value=False)
    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)

    slow_base = df["ema_slow"].where(df["ema_slow"].ne(0))
    fast_base = df["ema_fast"].where(df["ema_fast"].ne(0))
    df["score"] = (
        (df["ema_fast"] - df["ema_slow"]) / slow_base
        + (df["close"] - df["ema_fast"]) / fast_base
    ).replace([float("inf"), float("-inf")], pd.NA).fillna(0.0)

    return finalize_signals(df, buy_cond, sell_cond)
