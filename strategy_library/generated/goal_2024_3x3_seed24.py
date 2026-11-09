"""Volatility compression release with trend and volume confirmation.

Hypothesis: a multi-session contraction in true range followed by a close
through a prior range ceiling, with expanding participation and a rising
intermediate trend, marks a supply-demand imbalance that can persist.
An alternative is to buy pullbacks within the trend; the compression-release
rule waits for range expansion and accepts fewer but later entries.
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
    "name": "goal_2024_3x3_volatility_compression_release",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "波幅收敛后收盘突破前期区间，且成交参与增强、长期均线向上，代表可持续的供需失衡。",
    "alternative": "趋势内回撤入场成本更低，但压缩释放规则更强调方向确认，可能错过未形成窄幅整理的强势行情。",
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    x = df.copy()
    g = x.groupby("stock_code", sort=False, observed=True)
    c = g["close"]
    previous_close = c.shift(1)
    true_range = pd.concat(
        [x["high"] - x["low"], (x["high"] - previous_close).abs(), (x["low"] - previous_close).abs()], axis=1
    ).max(axis=1)
    x["atr10"] = true_range.groupby(x["stock_code"], sort=False).transform(
        lambda s: s.rolling(10, min_periods=8).mean()
    )
    x["atr50"] = true_range.groupby(x["stock_code"], sort=False).transform(
        lambda s: s.rolling(50, min_periods=40).mean()
    )
    x["compression"] = x["atr10"] / x["atr50"].replace(0.0, np.nan)
    x["compression_prev"] = x["compression"].groupby(x["stock_code"], sort=False).shift(1)
    x["range_high20_prev"] = g["high"].transform(lambda s: s.rolling(20, min_periods=20).max().shift(1))
    x["range_low10_prev"] = g["low"].transform(lambda s: s.rolling(10, min_periods=10).min().shift(1))
    x["ma20"] = c.transform(lambda s: s.rolling(20, min_periods=20).mean())
    x["ma50"] = c.transform(lambda s: s.rolling(50, min_periods=50).mean())
    x["ma50_prev10"] = c.transform(lambda s: s.rolling(50, min_periods=50).mean().shift(10))
    x["ret20"] = c.transform(lambda s: s.pct_change(20))
    x["ret60"] = c.transform(lambda s: s.pct_change(60))
    x["volume_ma20"] = g["volume"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    x["volume_ratio"] = x["volume"] / x["volume_ma20"].replace(0.0, np.nan)
    x["breakout_margin"] = x["close"] / x["range_high20_prev"] - 1.0
    x["close_location"] = (x["close"] - x["low"]) / (x["high"] - x["low"]).replace(0.0, np.nan)
    x["body_return"] = x["close"] / x["open"] - 1.0
    return x


def _signals(df: pd.DataFrame):
    x = df.copy()
    compressed = x["compression"] < 0.78
    release = (x["close"] > x["range_high20_prev"]) & (x["breakout_margin"] < 0.12)
    trend = (x["close"] > x["ma50"]) & (x["ma50"] > x["ma50_prev10"]) & (x["ma20"] > x["ma50"])
    participation = x["volume_ratio"].between(1.15, 4.0)
    buy = (compressed & release & trend & participation & (x["ret20"] > 0) & (x["ret60"] > 0)).fillna(False)
    sell = ((x["close"] < x["ma20"] * 0.97) | (x["close"] < x["range_low10_prev"] * 0.99)).fillna(False)
    x["priority"] = (
        (
            1.8 * x["breakout_margin"]
            + 0.40 * x["ret20"]
            + 0.25 * x["ret60"]
            + 0.10 * x["volume_ratio"].clip(0.0, 4.0)
            - 0.15 * x["compression"]
        )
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
