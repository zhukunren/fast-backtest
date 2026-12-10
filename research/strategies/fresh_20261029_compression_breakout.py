"""Causal price-base compression followed by a funded range breakout.

The hypothesis is that a short, quiet base in an established intermediate trend
can leave little overhead supply. A funded breakout followed by a quiet support
retest can provide evidence that former resistance holds. All formulas are local to
this module; no learned weights, security lists or calendar exceptions are used.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    SignalBatch,
    compute_feature_batch,
    compute_signal_batch,
)

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "fresh_20261029_compression_breakout",
    "required_fields": [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
        "net_mf_amount",
    ],
    "price_columns": ["amount", "net_mf_amount"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 5,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "family": "price_base_compression_breakout",
    "hypothesis": "中期趋势中的压缩基底突破回踩提供供需再平衡位置；连续完整会话的报告净流入可能帮助区分持续需求和短暂价格扰动。",
    "selection": "八日基底和五日/二十日收缩后放量突破，一至十五日等待首次三日回落；保持中期相对强势，且滞后三报告净额比例脱离合格截面最弱四分位。",
    "priority": "优先截至上一完整市场会话的三日净流入/匹配成交额较高的回踩候选，再考虑基底需求方向、趋势效率和相对强度；报告净值不等同机构持仓。",
    "timing": "合格且历史完整同日样本的二十日趋势广度、五日上涨广度均至少48%，单日收益中位数至少-1.2%。",
    "exit": "技术事件累计峰值曾回升后短趋势转弱退出；峰值回撤、9%价格失效、10日均价与25日到期保留，不按净流量延缓短退出。",
    "alternative": "可用波动率带宽替代价格区间收缩；本模块选价格基底以直接对应可观察阻力。",
    "units": "net_mf_amount来自Tushare moneyflow，单位万元；乘10匹配amount千元。报告19点更新且缺逐行发布时间，lag一个完整市场会话并配对amount，要求连续3个有效报告；0保留，缺失/陈旧/非有限不补零。普通滞后不构成sealed PIT保证。",
    "iteration": "第十六轮去掉五日广度失败：收益49.35%、回撤19.56%、胜率57.92%、202笔，数量增加未改善利润。恢复第十五轮广度与其他规则，只加三报告净额比例percentile>=0.25需求确认。自家169段中最低四分位34段仅16胜、均段-0.554%，与持续需求假设不符；这不是删除后的替代回测。代价为漏掉抛压吸收后的反弹、笔数可能不足；不改退出或排序权重。",
}
STRATEGY_LIMITS: dict[str, int] = {}


def _window(values: pd.Series, codes: pd.Series, size: int, kind: str) -> pd.Series:
    """The caller has already stably sorted stock/date before every window."""
    grouped = values.groupby(codes, sort=False)
    if kind == "mean":
        return grouped.transform(lambda part: part.rolling(size, min_periods=size).mean())
    if kind == "max":
        return grouped.transform(lambda part: part.rolling(size, min_periods=size).max())
    return grouped.transform(lambda part: part.rolling(size, min_periods=size).min())


def _compute_panel_features(df: pd.DataFrame, universe_eligible: np.ndarray | None = None) -> pd.DataFrame:
    out = df.copy()
    fields = STRATEGY_META["required_fields"]
    work = df.loc[:, fields].copy()
    work["cb_original_position"] = np.arange(len(work), dtype=np.int64)
    work["cb_sample_eligible"] = (
        np.ones(len(work), dtype=bool)
        if universe_eligible is None
        else np.asarray(universe_eligible, dtype=bool).copy()
    )
    work = work.sort_values(["stock_code", "trade_date"], kind="mergesort")
    codes = work["stock_code"]
    close = work["close"].astype(float)
    high = work["high"].astype(float)
    low = work["low"].astype(float)
    open_price = work["open"].astype(float)
    volume = work["volume"].astype(float)
    amount = work["amount"].astype(float)
    previous = close.groupby(codes, sort=False).shift(1)
    raw_moneyflow = work["net_mf_amount"].astype(float)
    market_dates = pd.Index(work["trade_date"].unique()).sort_values()
    market_session_numbers = pd.Series(np.arange(len(market_dates), dtype=np.int64), index=market_dates)
    session_number = work["trade_date"].map(market_session_numbers)
    prior_session_number = session_number.groupby(codes, sort=False).shift(1)
    fresh_report = session_number.sub(prior_session_number).eq(1)
    prior_moneyflow = raw_moneyflow.groupby(codes, sort=False).shift(1) * 10.0
    prior_report_amount = amount.groupby(codes, sort=False).shift(1)
    valid_report = (
        fresh_report & np.isfinite(prior_moneyflow) & prior_report_amount.gt(0.0) & np.isfinite(prior_report_amount)
    )
    flow_three_ratio = _window(prior_moneyflow.where(valid_report), codes, 3, "mean").div(
        _window(prior_report_amount.where(valid_report), codes, 3, "mean")
    )
    return_one = close.div(previous).sub(1.0)
    absolute_path_sixty = _window(return_one.abs(), codes, 60, "mean") * 60.0
    mean_three = _window(close, codes, 3, "mean")
    mean_ten = _window(close, codes, 10, "mean")
    mean_twenty = _window(close, codes, 20, "mean")
    mean_fifty = _window(close, codes, 50, "mean")
    high_five = _window(high, codes, 5, "max").groupby(codes, sort=False).shift(1)
    low_five = _window(low, codes, 5, "min").groupby(codes, sort=False).shift(1)
    base_high = _window(high, codes, 8, "max").groupby(codes, sort=False).shift(1)
    base_low = _window(low, codes, 8, "min").groupby(codes, sort=False).shift(1)
    high_twenty = _window(high, codes, 20, "max").groupby(codes, sort=False).shift(1)
    low_twenty = _window(low, codes, 20, "min").groupby(codes, sort=False).shift(1)
    high_sixty = _window(high, codes, 60, "max")
    return_twenty = close.div(close.groupby(codes, sort=False).shift(20)).sub(1.0)
    return_sixty = close.div(close.groupby(codes, sort=False).shift(60)).sub(1.0)
    return_five = close.div(close.groupby(codes, sort=False).shift(5)).sub(1.0)
    return_three = close.div(close.groupby(codes, sort=False).shift(3)).sub(1.0)
    prior_volume = _window(volume, codes, 20, "mean").groupby(codes, sort=False).shift(1)
    volume_ratio = volume.div(prior_volume)
    mean_amount = _window(amount, codes, 20, "mean")
    base_width = base_high.div(base_low).sub(1.0)
    compression = (high_five - low_five).div((high_twenty - low_twenty).replace(0.0, np.nan))
    close_location = (close - low).div((high - low).replace(0.0, np.nan))
    candle_body = (close - open_price).div(previous)
    directional_volume = (close - open_price).div((high - low).replace(0.0, np.nan)).clip(-1.0, 1.0).fillna(
        0.0
    ) * volume
    base_demand_balance = (
        _window(directional_volume, codes, 8, "mean")
        .div(_window(volume, codes, 8, "mean").replace(0.0, np.nan))
        .groupby(codes, sort=False)
        .shift(1)
    )

    breakout = (
        base_width.between(0.035, 0.24)
        & compression.between(0.12, 0.82)
        & close.ge(base_high * 1.002)
        & return_one.between(0.018, 0.135)
        & candle_body.ge(0.010)
        & close_location.ge(0.72)
        & volume_ratio.between(1.15, 4.5)
        & amount.ge(30000.0)
        & mean_amount.ge(20000.0)
        & close.gt(mean_twenty)
        & mean_twenty.gt(mean_fifty * 0.985)
        & close.lt(mean_twenty * 1.20)
        & close.ge(high_sixty * 0.90)
        & return_twenty.between(-0.02, 0.35)
        & return_sixty.between(0.10, 1.20)
        & base_demand_balance.ge(0.03)
    ).fillna(False)
    stock_bar = work.groupby("stock_code", sort=False).cumcount().astype(float)
    breakout_bar = stock_bar.where(breakout).groupby(codes, sort=False).ffill()
    breakout_close = close.where(breakout).groupby(codes, sort=False).ffill()
    breakout_demand_balance = base_demand_balance.where(breakout).groupby(codes, sort=False).ffill()
    support = base_high.where(breakout).groupby(codes, sort=False).ffill()
    breakout_age = stock_bar - breakout_bar

    # The sample is the fixed eligible universe with usable causal history.
    # Missing/warm-up rows are excluded from both breadth denominators.
    sample = work["cb_sample_eligible"] & mean_twenty.notna() & return_five.notna() & volume.gt(0.0)
    sample_dates = work["trade_date"]
    breadth_twenty = (
        close.gt(mean_twenty).astype(float).where(sample).groupby(sample_dates, sort=True).transform("mean")
    )
    breadth_five = return_five.gt(0.0).astype(float).where(sample).groupby(sample_dates, sort=True).transform("mean")
    median_return = return_one.where(sample).groupby(sample_dates, sort=True).transform("median")
    relative_strength = (
        return_sixty.where(sample & return_sixty.notna())
        .groupby(sample_dates, sort=True)
        .rank(method="average", pct=True)
    )
    flow_percentile = (
        flow_three_ratio.where(sample & np.isfinite(flow_three_ratio))
        .groupby(sample_dates, sort=True)
        .rank(method="average", pct=True)
    )
    trend_efficiency = return_sixty.div(absolute_path_sixty.replace(0.0, np.nan))
    market_support = breadth_twenty.ge(0.48) & breadth_five.ge(0.48) & median_return.ge(-0.012)
    retest_price_shape = (
        breakout_age.between(1, 15)
        & low.le(support * 1.025)
        & close.div(support).between(0.955, 1.020)
        & close.div(breakout_close).between(0.89, 1.020)
        & return_one.between(-0.065, 0.025)
        & return_three.between(-0.10, 0.005)
        & candle_body.ge(-0.035)
        & close_location.ge(0.35)
        & volume_ratio.between(0.40, 1.85)
        & close.gt(mean_twenty * 0.975)
        & mean_twenty.gt(mean_fifty * 0.985)
        & amount.ge(30000.0)
    ).fillna(False)
    retest_strength_ok = (relative_strength.ge(0.55) & trend_efficiency.ge(0.08)).fillna(False)
    prior_flow_window_valid = (flow_percentile.notna() & np.isfinite(flow_three_ratio)).fillna(False)
    demand_confirmed = flow_percentile.ge(0.25).fillna(False)
    retest = retest_price_shape & retest_strength_ok & prior_flow_window_valid & market_support & demand_confirmed
    retest_number = retest.astype(np.int64).groupby([codes, breakout_bar], sort=False).cumsum()
    entry = retest & retest_number.eq(1)
    last_event_bar = stock_bar.where(entry).groupby(codes, sort=False).ffill()
    event_age = stock_bar - last_event_bar
    event_close = close.where(entry).groupby(codes, sort=False).ffill()
    event_support = support.where(entry).groupby(codes, sort=False).ffill()
    event_gain = close.div(event_close).sub(1.0)
    event_peak = close.groupby([codes, last_event_bar], sort=False).cummax()
    event_peak_gain = event_peak.div(event_close).sub(1.0)
    exit_intent = (
        event_age.ge(25)
        | close.lt(event_support * 0.910)
        | close.lt(mean_twenty * 0.930)
        | (event_age.ge(1) & event_gain.le(-0.090))
        | (event_age.ge(2) & event_peak_gain.ge(0.018) & close.lt(mean_three) & return_one.lt(0.0))
        | (event_age.ge(2) & event_peak_gain.ge(0.075) & close.lt(event_peak * 0.950))
        | (event_age.ge(5) & event_gain.ge(0.010) & close.lt(mean_ten))
        | (breadth_twenty.lt(0.25) & median_return.lt(-0.025))
    ).fillna(False)
    priority = (
        (
            flow_percentile.clip(0.0, 1.0) * 5.0
            + breakout_demand_balance.clip(0.0, 1.0) * 2.0
            + trend_efficiency.clip(0.0, 1.5) * 3.0
            + relative_strength.clip(0.0, 1.0)
            + (1.04 - close.div(support)).clip(0.0, 0.10) * 15.0
            + (1.8 - volume_ratio).clip(0.0, 1.5) * 0.5
            + close_location.clip(0.0, 1.0) * 0.5
        )
        .replace([np.inf, -np.inf], np.nan)
        .fillna(0.0)
    )
    work["cb_entry"] = entry.astype(bool)
    work["cb_exit"] = exit_intent.astype(bool)
    work["cb_priority"] = priority.astype(float)
    work["cb_prior_three_flow_ratio"] = flow_three_ratio.astype(float)
    work["cb_prior_flow_percentile"] = flow_percentile.astype(float)
    work["cb_breakout_event"] = breakout.astype(bool)
    work["cb_retest_price_shape"] = retest_price_shape.astype(bool)
    work["cb_retest_strength_ok"] = retest_strength_ok.astype(bool)
    work["cb_market_support"] = market_support.fillna(False).astype(bool)
    work["cb_prior_flow_window_valid"] = prior_flow_window_valid.astype(bool)
    work["cb_demand_confirmed"] = demand_confirmed.astype(bool)
    work["cb_breakout_age"] = breakout_age.astype(float)
    work["cb_event_age"] = event_age.astype(float)
    work = work.sort_values("cb_original_position", kind="mergesort")
    for name in [
        "cb_entry",
        "cb_exit",
        "cb_priority",
        "cb_prior_three_flow_ratio",
        "cb_prior_flow_percentile",
        "cb_breakout_event",
        "cb_retest_price_shape",
        "cb_retest_strength_ok",
        "cb_market_support",
        "cb_prior_flow_window_valid",
        "cb_demand_confirmed",
        "cb_breakout_age",
        "cb_event_age",
    ]:
        out[name] = work[name].to_numpy(copy=True)
    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    buy = out["cb_entry"].astype(bool).copy()
    sell = out["cb_exit"].astype(bool).copy()
    out["candidate_priority"] = out["cb_priority"].to_numpy(dtype=float, copy=True)
    return buy, sell, out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        eligible = panel.universe_eligible
        return compute_feature_batch(
            panel, lambda frame: _compute_panel_features(frame, eligible), strategy_meta=self.STRATEGY_META
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
