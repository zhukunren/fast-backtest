import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "volatility_contraction_upward_breakout",
    "hypothesis": "波动率收缩表明筹码与价格波动趋于稳定；随后放量突破近期高点，可能反映新增买盘推动并提高突破延续概率。",
    "sort_spec": [{"column": "score", "ascending": False}],
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "open", "high", "low", "close", "volume"],
    "universe_assumption": "A股日频、可交易且已完成基础上市状态与流动性过滤的股票池。",
    "validation": "按交易日滚动回测，信号在突破日收盘后生成；检验次日及后续5至20个交易日收益，并分层比较收缩程度、突破幅度和量比，同时计入涨跌停、停牌与交易成本约束。",
    "expected_market_regimes": ["震荡整理后的趋势启动", "市场风险偏好稳定或回升", "个股成交活跃度扩张"],
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.copy().sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    prev_close = df["close"].shift(1)
    true_range = pd.concat(
        [
            df["high"] - df["low"],
            (df["high"] - prev_close).abs(),
            (df["low"] - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    normalized_range = true_range.div(prev_close.where(prev_close > 0))

    short_vol = normalized_range.rolling(5, min_periods=5).mean().shift(1)
    baseline_vol = normalized_range.rolling(20, min_periods=20).mean().shift(1)
    prior_high = df["high"].rolling(20, min_periods=20).max().shift(1)
    prior_volume_mean = df["volume"].rolling(20, min_periods=20).mean().shift(1)

    contraction = short_vol < baseline_vol * 0.70
    breakout = df["close"] > prior_high
    volume_expansion = df["volume"] > prior_volume_mean * 1.20

    breakout_strength = df["close"].div(prior_high).sub(1.0)
    volume_ratio = df["volume"].div(prior_volume_mean.where(prior_volume_mean > 0))
    contraction_strength = baseline_vol.div(short_vol.where(short_vol > 0))
    df["score"] = (
        breakout_strength.clip(lower=0, upper=0.20) * 100.0
        + volume_ratio.clip(lower=0, upper=5.0)
        + contraction_strength.clip(lower=0, upper=5.0)
    ).fillna(0.0)

    exit_average = df["close"].rolling(10, min_periods=10).mean()
    buy_cond = (contraction & breakout & volume_expansion).fillna(False)
    sell_cond = (df["close"] < exit_average).fillna(False)
    return finalize_signals(df, buy_cond, sell_cond)
