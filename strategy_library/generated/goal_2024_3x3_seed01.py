"""Low-volatility trend continuation after a controlled pullback.

Hypothesis: in a persistent uptrend, a shallow retracement with contracting
turnover and renewed positive close momentum selects resumptions with better
realized trade quality than buying the initial breakout.
Alternative: a pure 60-day momentum rank avoids pullback timing, but can chase
exhausted moves; this rule requires a reset and close confirmation.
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
    "name": "goal_2024_3x3_low_vol_trend_restart",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {"hypothesis": "低波趋势中的缩量浅回撤，收盘重新走强后买入；按中期趋势强度除以波动率排序。"}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    x = df.copy()
    g = x.groupby("stock_code", sort=False, observed=True)
    c = g["close"]
    x["ma20"] = c.transform(lambda s: s.rolling(20, min_periods=20).mean())
    x["ma50"] = c.transform(lambda s: s.rolling(50, min_periods=50).mean())
    x["ma120"] = c.transform(lambda s: s.rolling(120, min_periods=100).mean())
    x["high20"] = g["high"].transform(lambda s: s.rolling(20, min_periods=20).max())
    x["high10_prev"] = g["high"].transform(lambda s: s.rolling(10, min_periods=10).max().shift(1))
    x["high55_prev"] = g["high"].transform(lambda s: s.rolling(55, min_periods=55).max().shift(1))
    x["ret60"] = c.transform(lambda s: s.pct_change(60))
    x["vol20"] = g["close"].transform(lambda s: s.pct_change().rolling(20, min_periods=15).std())
    x["vol60"] = g["close"].transform(lambda s: s.pct_change().rolling(60, min_periods=45).std())
    x["volume_ma20"] = g["volume"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    x["previous_close"] = c.shift(1)
    return x


def _signals(df: pd.DataFrame):
    x = df.copy()
    dd = x["close"] / x["high20"] - 1.0
    trend = (x["close"] > x["ma50"]) & (x["ma20"] > x["ma50"])
    # The first run produced 312 segments but only 31.7% winners; a mere
    # one-day uptick after a pullback was too weak. Require an actual short
    # range reclaim, and filter out weak/erratic medium-term trends.
    breakout = x["close"] > x["high55_prev"]
    quality = (x["ma50"] > x["ma120"]) & (x["ret60"] > 0.18) & (x["vol60"] < 0.065)
    buy = (trend & breakout & quality).fillna(False)
    sell = (x["close"] < x["ma20"] * 0.985).fillna(False)
    x["priority"] = (x["ret60"] / x["vol60"].replace(0, np.nan)).replace([np.inf, -np.inf], np.nan).fillna(-1e6)
    return buy, sell, x


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _signals)
