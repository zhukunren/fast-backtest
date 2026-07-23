import pandas as pd

from strategy_helpers import preprocess_ohlcv, finalize_signals


STRATEGY_META = {
    "name": "stable_liquidity_medium_strength",
    "hypothesis": "流动性稳定且中期趋势较强、但短期涨幅尚未过热的股票，后续更可能延续相对强势。",
    "sort_spec": {"column": "score", "ascending": False},
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "close", "amount"],
    "universe_assumption": "输入股票已完成基础可交易性、上市天数和异常证券过滤；amount单位在全样本内一致。",
    "validation": "按交易日进行截面排序并使用下一可交易日执行，计入交易成本；分年度及牛市、震荡市、熊市检验收益、回撤、换手率和容量，并排查停牌、涨跌停及幸存者偏差。",
    "expected_market_regimes": ["震荡偏强", "趋势上行", "流动性平稳"]
}


def trade_function(df):
    data = preprocess_ohlcv(df).copy()
    data = data.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    amount_mean_20 = data["amount"].rolling(20, min_periods=20).mean()
    amount_std_20 = data["amount"].rolling(20, min_periods=20).std(ddof=0)
    amount_cv_20 = amount_std_20.div(amount_mean_20.where(amount_mean_20.ne(0)))
    amount_ratio = data["amount"].div(amount_mean_20.where(amount_mean_20.ne(0)))

    medium_return = data["close"].pct_change(60, fill_method=None)
    short_return = data["close"].pct_change(5, fill_method=None)
    trend_mean_20 = data["close"].rolling(20, min_periods=20).mean()
    trend_mean_60 = data["close"].rolling(60, min_periods=60).mean()

    data["liquidity_stability_20"] = 1.0 / (1.0 + amount_cv_20.clip(lower=0))
    data["medium_strength_60"] = medium_return
    data["short_return_5"] = short_return
    data["score"] = (
        medium_return.clip(lower=-0.30, upper=0.80)
        + 0.20 * data["liquidity_stability_20"]
        - 0.50 * short_return.clip(lower=0).pow(2)
    ).fillna(-1.0)

    liquid_and_stable = (
        amount_mean_20.gt(0)
        & amount_cv_20.le(0.60)
        & amount_ratio.between(0.50, 2.00)
    )
    medium_strong = (
        medium_return.between(0.08, 0.60)
        & data["close"].gt(trend_mean_20)
        & trend_mean_20.gt(trend_mean_60)
    )
    not_overheated = short_return.between(-0.03, 0.10)

    buy_cond = (liquid_and_stable & medium_strong & not_overheated).fillna(False)
    sell_cond = (
        data["close"].lt(trend_mean_20)
        | medium_return.lt(0)
        | short_return.gt(0.18)
        | amount_ratio.gt(3.0)
    ).fillna(False)

    return finalize_signals(data, buy_cond, sell_cond)
