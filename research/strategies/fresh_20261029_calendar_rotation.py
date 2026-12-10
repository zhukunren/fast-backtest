"""周度日内/隔夜carry轮换：周五确认路径分解，下周开盘至周四观察。"""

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
    "name": "fresh_20261029_calendar_rotation",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 5,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
    "independence": {
        "signal_family": "calendar_weekly_overnight_intraday_carry_rotation",
        "research_basis": "raw_market_data",
    },
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "本周多数交易日呈现日内上涨、隔夜开盘下压而全周收盘回报不高的股票，可能有持续的时段carry差异；周五确认，下一交易日开盘买入，周四收盘退出。普通周该持有段含4个日内段与3个隔夜段，跨周持续性仍须真实回测。",
    "calendar_basis": "周键为W-FRI，只用本周截至当日累计日内close/open与隔夜open/上一close因子。普通周下周开盘至周四收盘少承受一次相对日内段的隔夜段，这只是时段数量事实，不保证正收益；节假日可能改变实际段数或延长持有，不读取未来行情日历补齐。",
    "features": "OHLCV独立构造同周日内和隔夜因子cumprod、正日内/负隔夜天数占比、有效观测数，并验证同周所有股票收益与市场上一已观测交易日配对新鲜；缺失或停牌后旧配对的周不入选。eligible且新鲜、历史有效的同日样本仅提供广度和日均收益。历史排序为(4*log(日内累计因子)+3*log(隔夜累计因子))/本周观测数，4/3来自普通持有段数，无未来标签或拟合权重。",
    "choice": "日历同时确定周内路径统计和下周持有日内/隔夜配比；不把过去日内收益当作可当日卖出的持仓收益。适用替代只看全周close-to-close动量，但它掩盖两种时段的抵消；输入允许直接分解，所以选择可核对的价格恒等式而非不可观测对冲流。日内正、隔夜负的身份解释及持续性未证实。",
    "execution": "固定原唯一panel、股票池、legacy引擎、1x5槽位、next-open买/signal-close卖、T+1及全部费用；策略不读实际持仓、成本或NAV。",
    "iteration": "R18有效：收益-30.29%、DD31.97%、胜率34.52%、197段、均段-0.87%、trimmed均段-2.17%，角色组合整体无优势，不能归因beta单项。现放弃到期代理，检验实际价格日内/隔夜分解与下一周固定持有配比；代价为跨周持续可能消失、负隔夜压力可继续、节假日改变段数，仍无绩效证据。R9入场日mark受T+1锁定，不主张入场日提前卖或OHLC极值可兑现。",
}
STRATEGY_LIMITS: dict[str, int] = {}


def _compute_panel_features(df: pd.DataFrame, universe_eligible: np.ndarray | None) -> pd.DataFrame:
    """Compute on sorted private data, return independent columns in input order."""
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    work = df.loc[:, ["trade_date", "stock_code", "open", "high", "low", "close", "volume"]].copy()
    work["calendar_original_position"] = np.arange(len(work), dtype=np.int64)
    work["calendar_eligible"] = (
        np.ones(len(work), dtype=bool)
        if universe_eligible is None
        else np.asarray(universe_eligible, dtype=bool).copy()
    )
    work = work.sort_values(["stock_code", "trade_date"], kind="mergesort")
    groups = work.groupby("stock_code", sort=False)
    close = work["close"]
    prior_date = groups["trade_date"].shift(1)
    work["calendar_r1"] = close.div(groups["close"].shift(1)).sub(1.0)
    work["calendar_r5"] = close.div(groups["close"].shift(5)).sub(1.0)
    work["calendar_r20"] = close.div(groups["close"].shift(20)).sub(1.0)
    work["calendar_r60"] = close.div(groups["close"].shift(60)).sub(1.0)
    work["calendar_ma20"] = groups["close"].transform(lambda values: values.rolling(20, min_periods=20).mean())
    volume20 = groups["volume"].transform(lambda values: values.rolling(20, min_periods=20).mean())
    work["calendar_volume_ratio"] = work["volume"].div(volume20.replace(0.0, np.nan))
    work["calendar_intraday"] = close.div(work["open"].replace(0.0, np.nan)).sub(1.0)
    work["calendar_close_location"] = close.sub(work["low"]).div(work["high"].sub(work["low"]).replace(0.0, np.nan))
    dates = pd.Index(work["trade_date"].drop_duplicates()).sort_values()
    previous_market_date = pd.Series(dates, index=dates).shift(1)
    work["calendar_pair_fresh"] = prior_date.eq(work["trade_date"].map(previous_market_date))
    sample = (
        work["calendar_eligible"]
        & work["calendar_pair_fresh"]
        & np.isfinite(work["calendar_r1"])
        & np.isfinite(work["calendar_ma20"])
        & close.gt(0.0)
        & work["volume"].gt(0.0)
    )
    market = pd.DataFrame(
        {
            "trade_date": work.loc[sample, "trade_date"],
            "daily_return": work.loc[sample, "calendar_r1"],
            "above_ma20": close.loc[sample].gt(work.loc[sample, "calendar_ma20"]).astype(float),
        }
    )
    daily = market.groupby("trade_date", sort=True).agg(
        calendar_market_return=("daily_return", "mean"), calendar_breadth=("above_ma20", "mean")
    )
    work["calendar_market_return"] = work["trade_date"].map(daily["calendar_market_return"])
    work["calendar_breadth"] = work["trade_date"].map(daily["calendar_breadth"])
    day_factor = close.div(work["open"].replace(0.0, np.nan))
    night_factor = work["open"].div(groups["close"].shift(1).replace(0.0, np.nan))
    paired = (
        work["calendar_pair_fresh"]
        & np.isfinite(day_factor)
        & np.isfinite(night_factor)
        & day_factor.gt(0.0)
        & night_factor.gt(0.0)
    )
    work["calendar_day_factor"] = day_factor.where(paired)
    work["calendar_night_factor"] = night_factor.where(paired)
    work["calendar_valid_pair"] = paired.astype(np.int64)
    work["calendar_day_positive"] = (paired & day_factor.gt(1.0)).astype(np.int64)
    work["calendar_night_negative"] = (paired & night_factor.lt(1.0)).astype(np.int64)
    week_key = work["trade_date"].dt.to_period("W-FRI")
    week_groups = work.groupby([work["stock_code"], week_key], sort=False)
    week_count = week_groups.cumcount().add(1)
    day_product = week_groups["calendar_day_factor"].cumprod()
    night_product = week_groups["calendar_night_factor"].cumprod()
    work["calendar_week_count"] = week_count
    work["calendar_week_valid_count"] = week_groups["calendar_valid_pair"].cumsum()
    work["calendar_week_day_return"] = day_product.sub(1.0)
    work["calendar_week_night_return"] = night_product.sub(1.0)
    work["calendar_week_total_return"] = day_product.mul(night_product).sub(1.0)
    work["calendar_week_day_positive_fraction"] = week_groups["calendar_day_positive"].cumsum().div(week_count)
    work["calendar_week_night_negative_fraction"] = week_groups["calendar_night_negative"].cumsum().div(week_count)
    work["calendar_historical_carry_balance"] = (4.0 * np.log(day_product) + 3.0 * np.log(night_product)).div(
        week_count
    )
    work["calendar_weekday"] = work["trade_date"].dt.dayofweek.astype(np.int64)
    work = work.sort_values("calendar_original_position", kind="mergesort")
    own_columns = [
        "calendar_r1",
        "calendar_r5",
        "calendar_r20",
        "calendar_r60",
        "calendar_ma20",
        "calendar_volume_ratio",
        "calendar_intraday",
        "calendar_close_location",
        "calendar_pair_fresh",
        "calendar_market_return",
        "calendar_breadth",
        "calendar_weekday",
        "calendar_week_count",
        "calendar_week_valid_count",
        "calendar_week_day_return",
        "calendar_week_night_return",
        "calendar_week_total_return",
        "calendar_week_day_positive_fraction",
        "calendar_week_night_negative_fraction",
        "calendar_historical_carry_balance",
    ]
    for column in own_columns:
        out[column] = work[column].to_numpy(copy=True)
    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    liquid = out["volume"].gt(0.0) & out["calendar_volume_ratio"].between(0.5, 2.0) & out["calendar_pair_fresh"]
    market_ok = out["calendar_breadth"].gt(0.25) & out["calendar_market_return"].gt(-0.02)
    week_path = (
        out["calendar_week_count"].ge(4)
        & out["calendar_week_valid_count"].eq(out["calendar_week_count"])
        & out["calendar_week_day_return"].between(0.06, 0.30)
        & out["calendar_week_night_return"].between(-0.20, -0.04)
        & out["calendar_week_total_return"].between(-0.04, 0.10)
        & out["calendar_week_day_positive_fraction"].ge(0.60)
        & out["calendar_week_night_negative_fraction"].ge(0.60)
        & out["calendar_historical_carry_balance"].gt(0.0)
    )
    trend_and_confirmation = (
        out["calendar_r20"].between(-0.10, 0.40)
        & out["calendar_r60"].between(-0.15, 0.80)
        & out["calendar_r1"].between(-0.03, 0.03)
        & out["calendar_intraday"].gt(0.005)
        & out["calendar_close_location"].ge(0.55)
        & out["close"].gt(out["calendar_ma20"] * 0.90)
    )
    carry_choice = liquid & market_ok & week_path & trend_and_confirmation
    sell_cond = (
        (
            out["calendar_weekday"].eq(3)
            | (out["calendar_weekday"].eq(4) & ~carry_choice)
            | out["calendar_r1"].lt(-0.07)
            | out["close"].lt(out["calendar_ma20"] * 0.90)
            | out["calendar_breadth"].lt(0.15)
            | out["calendar_market_return"].lt(-0.04)
        )
        .fillna(False)
        .astype(bool)
    )
    buy_cond = (out["calendar_weekday"].eq(4) & carry_choice & ~sell_cond).fillna(False).astype(bool)
    priority = out["calendar_historical_carry_balance"]
    out["candidate_priority"] = priority.replace([np.inf, -np.inf], np.nan).fillna(-100.0).astype(float)
    return buy_cond, sell_cond, out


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
