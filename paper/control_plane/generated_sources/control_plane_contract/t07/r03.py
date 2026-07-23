import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "near_stage_high_mild_pullback_restrengthening",
    "hypothesis": "接近阶段新高的股票若只经历温和回调，并在短期趋势重新走强时买入，可能受益于强势趋势延续。",
    "sort_spec": {"column": "score", "ascending": False},
    "portfolio_num_j": 20,
    "portfolio_num_i": 5,
    "required_fields": ["trade_date", "open", "high", "low", "close", "volume"],
    "universe_assumption": "输入数据已限定为可交易的A股日线研究股票池，并按证券分别调用本策略。",
    "validation": "使用滚动样本外回测，检验不同市场阶段、持有期及交易成本下的收益、回撤、换手率和信号覆盖率，并排查涨跌停与停牌影响。",
    "expected_market_regimes": ["震荡上行", "结构性牛市", "趋势延续明显的市场"],
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.copy().sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    close = pd.to_numeric(df["close"], errors="coerce")
    volume = pd.to_numeric(df["volume"], errors="coerce")

    stage_high = close.rolling(60, min_periods=30).max()
    recent_peak = close.rolling(10, min_periods=5).max()
    ma5 = close.rolling(5, min_periods=5).mean()
    ma10 = close.rolling(10, min_periods=10).mean()
    volume_ma20 = volume.rolling(20, min_periods=10).mean()

    close_prev = close.shift(1)
    ma5_prev = ma5.shift(1)
    pullback = close / recent_peak - 1.0
    high_gap = close / stage_high - 1.0
    one_day_return = close.pct_change(1)

    near_high = high_gap.between(-0.08, 0.0)
    mild_pullback = pullback.between(-0.07, -0.015)
    strengthening = (close > close_prev) & (close > ma5) & (ma5 > ma5_prev) & (ma5 > ma10)
    liquid_confirmation = volume >= volume_ma20 * 0.8

    df["score"] = (
        (1.0 + high_gap.clip(lower=-0.08, upper=0.0) / 0.08) * 45.0
        + (1.0 - (pullback.abs() - 0.03).abs().clip(upper=0.04) / 0.04) * 25.0
        + one_day_return.clip(lower=0.0, upper=0.05) / 0.05 * 20.0
        + (volume / volume_ma20).clip(lower=0.0, upper=2.0).fillna(0.0) * 5.0
    ).fillna(0.0)

    buy_cond = (near_high & mild_pullback & strengthening & liquid_confirmation).fillna(False)
    sell_cond = ((close < ma10) | (close / stage_high - 1.0 < -0.12)).fillna(False)

    return finalize_signals(df, buy_cond, sell_cond)
