import pandas as pd

from strategy_helpers import preprocess_ohlcv, finalize_signals


STRATEGY_META = {
    "name": "near_stage_high_pullback_restrength",
    "hypothesis": "接近阶段新高的股票若仅经历温和回调，并以价格重新站上短期均线、成交量恢复确认走强，后续更可能延续原有上升趋势。",
    "sort_spec": [{"field": "score", "ascending": False}],
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "open", "high", "low", "close", "volume"],
    "universe_assumption": "A股日频、已完成基础可交易性过滤且价格采用一致复权口径的股票池。",
    "validation": "按trade_date进行滚动样本外回测，检查未来1/5/10日收益、最大回撤、换手率，并分年度及市场状态验证稳定性。",
    "expected_market_regimes": ["震荡偏强", "结构性上涨", "趋势上涨"]
}


def trade_function(df):
    df = preprocess_ohlcv(df).copy()
    df = df.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    close = df["close"].astype(float)
    high = df["high"].astype(float)
    volume = df["volume"].astype(float)

    stage_high = high.rolling(60, min_periods=40).max()
    recent_peak = close.rolling(10, min_periods=6).max()
    ma5 = close.rolling(5, min_periods=5).mean()
    ma10 = close.rolling(10, min_periods=8).mean()
    ma20 = close.rolling(20, min_periods=15).mean()
    vol_ma10 = volume.rolling(10, min_periods=8).mean()

    high_proximity = close / stage_high
    pullback_depth = 1.0 - close / recent_peak
    trend_strength = ma10 / ma20 - 1.0
    volume_ratio = volume / vol_ma10

    near_high = high_proximity.between(0.92, 1.01)
    mild_pullback = pullback_depth.between(0.015, 0.08)
    renewed_strength = (
        (close > ma5)
        & (close.shift(1) <= ma5.shift(1))
        & (close > close.shift(1))
        & (ma10 > ma20)
        & (volume_ratio >= 0.8)
    )

    buy_cond = (near_high & mild_pullback & renewed_strength).fillna(False)
    sell_cond = (
        ((close < ma10) & (close.shift(1) >= ma10.shift(1)))
        | (high_proximity < 0.88)
        | ((close < ma20) & (ma10 < ma20))
    ).fillna(False)

    df["score"] = (
        high_proximity.clip(0.0, 1.05) * 45.0
        + (1.0 - (pullback_depth - 0.04).abs().clip(0.0, 0.12) / 0.12) * 25.0
        + trend_strength.clip(-0.10, 0.15) * 120.0
        + volume_ratio.clip(0.0, 2.0) * 6.0
    ).fillna(0.0).astype(float)

    return finalize_signals(df, buy_cond, sell_cond)
