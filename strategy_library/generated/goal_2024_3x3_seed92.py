"""Accumulation-flow trend pullback strategy from daily OHLCV only.

The hypothesis is that persistent positive close-location volume during a
rising intermediate trend indicates absorption. A controlled return toward
the 20-session mean followed by a firm close is used to avoid buying the most
extended day. Flow pressure, medium-term return and volatility determine rank.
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
    "feature_scope": "stock",
    "name": "goal_2024_3x3_accumulation_flow_pullback",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "上升趋势中，持续的正向收盘位置成交量流代表承接；回踩20日均线后重新走强提供较低追价风险的入场点。",
    "alternative": "单看价格动量更简单，但无法区分高位分配与有承接的整理；OHLCV资金流代理只作排序和资格条件，不代表真实机构流量。",
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    x = df.copy()
    grouped = x.groupby("stock_code", sort=False, observed=True)
    close = grouped["close"]
    high_low = (x["high"] - x["low"]).replace(0.0, np.nan)
    close_location = ((2.0 * x["close"] - x["high"] - x["low"]) / high_low).clip(-1.0, 1.0).fillna(0.0)
    signed_volume = close_location * x["volume"].astype(float)
    x["flow20"] = signed_volume.groupby(x["stock_code"], sort=False).transform(
        lambda s: s.rolling(20, min_periods=16).sum()
    ) / grouped["volume"].transform(lambda s: s.rolling(20, min_periods=16).sum()).replace(0.0, np.nan)
    x["flow10"] = signed_volume.groupby(x["stock_code"], sort=False).transform(
        lambda s: s.rolling(10, min_periods=8).sum()
    ) / grouped["volume"].transform(lambda s: s.rolling(10, min_periods=8).sum()).replace(0.0, np.nan)
    x["ma20"] = close.transform(lambda s: s.rolling(20, min_periods=20).mean())
    x["ma50"] = close.transform(lambda s: s.rolling(50, min_periods=50).mean())
    x["ma50_lag10"] = close.transform(lambda s: s.rolling(50, min_periods=50).mean().shift(10))
    x["prev_close"] = close.shift(1)
    x["ret20"] = close.transform(lambda s: s.pct_change(20))
    x["ret60"] = close.transform(lambda s: s.pct_change(60))
    x["volatility20"] = close.transform(lambda s: s.pct_change().rolling(20, min_periods=15).std())
    x["high20"] = grouped["high"].transform(lambda s: s.rolling(20, min_periods=20).max())
    x["high3_prev"] = grouped["high"].transform(lambda s: s.rolling(3, min_periods=3).max().shift(1))
    x["pullback20"] = x["close"] / x["ma20"] - 1.0
    x["drawdown20"] = x["close"] / x["high20"] - 1.0
    x["close_location"] = close_location
    x["flow_acceleration"] = x["flow10"] - x["flow20"]
    return x


def _signals(df: pd.DataFrame):
    x = df.copy()
    trend = (x["close"] > x["ma50"]) & (x["ma50"] > x["ma50_lag10"]) & (x["ma20"] > x["ma50"])
    pullback = x["pullback20"].between(-0.045, 0.025) & (x["drawdown20"] > -0.12)
    flow = (x["flow20"] > 0.08) & (x["flow10"] > 0.02) & (x["flow_acceleration"] > -0.10)
    turn = (x["close"] > x["prev_close"]) & (x["close_location"] > 0.25)
    buy = (trend & pullback & flow & turn & (x["ret20"] > 0.01) & (x["ret60"] > 0.08)).fillna(False)
    sell = ((x["close"] < x["ma50"] * 0.97) | (x["drawdown20"] < -0.15) | (x["flow20"] < -0.18)).fillna(False)
    x["priority"] = (
        (1.2 * x["flow20"] + 0.55 * x["flow10"] + 0.28 * x["ret20"] + 0.22 * x["ret60"] - 0.20 * x["volatility20"])
        .replace([np.inf, -np.inf], np.nan)
        .fillna(-1e6)
    )
    return buy, sell, x


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _signals)
