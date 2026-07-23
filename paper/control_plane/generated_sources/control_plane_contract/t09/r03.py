import pandas as pd

from strategy_utils import preprocess_ohlcv, finalize_signals


STRATEGY_META = {
    "name": "volatility_contraction_upside_breakout",
    "hypothesis": "波动率收缩代表筹码趋于稳定；价格向上突破近期高点且成交量高于近期均值时，突破延续的概率更高。",
    "sort_spec": {"column": "score", "ascending": False},
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "open", "high", "low", "close", "volume"],
    "universe_assumption": "A股日频、已完成基础可交易性过滤且OHLCV字段有效的股票池。",
    "validation": "按交易日滚动验证，并分别检查突破阈值、量能阈值和波动率收缩比例的稳健性；所有指标仅使用当日及历史数据。",
    "expected_market_regimes": ["震荡后转强", "趋势启动", "风险偏好改善"],
}


def trade_function(df):
    data = preprocess_ohlcv(df)
    data = data.sort_values("trade_date", kind="mergesort").copy()

    returns = data["close"].pct_change()
    short_vol = returns.rolling(5, min_periods=5).std()
    long_vol = returns.rolling(20, min_periods=20).std()
    prior_high = data["high"].rolling(20, min_periods=20).max().shift(1)
    prior_avg_volume = data["volume"].rolling(20, min_periods=20).mean().shift(1)
    exit_average = data["close"].rolling(10, min_periods=10).mean()

    contraction_ratio = short_vol.shift(1) / long_vol.shift(1).replace(0, pd.NA)
    breakout_ratio = data["close"] / prior_high.replace(0, pd.NA) - 1.0
    volume_ratio = data["volume"] / prior_avg_volume.replace(0, pd.NA)

    buy_cond = (
        (contraction_ratio < 0.65)
        & (data["close"] > prior_high)
        & (volume_ratio > 1.0)
    ).fillna(False)
    sell_cond = (data["close"] < exit_average).fillna(False)

    data["score"] = (
        breakout_ratio.clip(lower=0).fillna(0.0) * 100.0
        + (volume_ratio - 1.0).clip(lower=0).fillna(0.0)
        + (1.0 - contraction_ratio).clip(lower=0).fillna(0.0)
    ).astype(float)

    return finalize_signals(data, buy_cond, sell_cond)
