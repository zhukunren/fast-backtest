import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "volume_expansion_early_start",
    "hypothesis": "成交量相对过去20日基准突然放大、价格温和走强且近5日涨幅有限，可能反映资金在大幅拉升前开始集中买入。",
    "sort_spec": {"column": "score", "ascending": False},
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "open", "high", "low", "close", "volume"],
    "universe_assumption": "输入为单只A股的日频前复权OHLCV数据，并已排除长期停牌及明显异常记录。",
    "validation": "按交易日滚动进行样本外验证，并分年度比较信号后5日、10日和20日收益、胜率、换手率及最大回撤。",
    "expected_market_regimes": ["震荡后转强", "上升趋势初期", "风险偏好改善期"],
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.copy()
    df = df.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    prior_volume_mean = df["volume"].rolling(20, min_periods=10).mean().shift(1)
    volume_ratio = df["volume"].div(prior_volume_mean.where(prior_volume_mean > 0))
    return_1d = df["close"].pct_change(1)
    return_5d = df["close"].pct_change(5)
    close_ma5 = df["close"].rolling(5, min_periods=5).mean()
    close_ma10 = df["close"].rolling(10, min_periods=10).mean()

    buy_cond = (
        (volume_ratio >= 2.0)
        & return_1d.between(0.0, 0.045)
        & return_5d.between(-0.03, 0.08)
        & (df["close"] >= close_ma5)
        & (close_ma5 >= close_ma10)
    ).fillna(False)

    sell_cond = (
        (df["close"] < close_ma10)
        | (return_5d > 0.15)
        | ((volume_ratio < 0.8) & (return_1d < 0.0))
    ).fillna(False)

    volume_component = volume_ratio.clip(lower=0.0, upper=4.0).div(4.0)
    momentum_component = return_1d.clip(lower=0.0, upper=0.045).div(0.045)
    not_extended_component = (1.0 - return_5d.clip(lower=0.0, upper=0.12).div(0.12))
    df["score"] = (
        0.55 * volume_component
        + 0.25 * momentum_component
        + 0.20 * not_extended_component
    ).replace([float("inf"), float("-inf")], pd.NA).fillna(0.0)

    return finalize_signals(df, buy_cond, sell_cond)
