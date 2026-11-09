"""Cross-sectional risk-adjusted relative strength with structural exits.

Rank candidates by same-date percentile ranks of 20/60-session momentum per
unit of realized volatility, while requiring a rising medium-term structure
and a contained drawdown from recent highs. Exit when trend or drawdown risk
breaks. All inputs are basic OHLCV and all rolling features are stock-local.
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
    "name": "goal_2024_3x3_risk_adjusted_relative_strength",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "横截面中，20/60日收益相对自身波动越强且中期结构向上、近期回撤受控的股票，后续相对表现更有延续性。",
    "alternative": "仅按原始中期收益排序会偏向高波动极端涨幅；风险调整动量降低此暴露，但可能错过高β领涨股。",
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    x = df.copy()
    g = x.groupby("stock_code", sort=False, observed=True)
    c = g["close"]
    x["ret20"] = c.transform(lambda s: s.pct_change(20))
    x["ret60"] = c.transform(lambda s: s.pct_change(60))
    x["vol20"] = c.transform(lambda s: s.pct_change().rolling(20, min_periods=16).std())
    x["vol60"] = c.transform(lambda s: s.pct_change().rolling(60, min_periods=48).std())
    x["ma20"] = c.transform(lambda s: s.rolling(20, min_periods=20).mean())
    x["ma50"] = c.transform(lambda s: s.rolling(50, min_periods=50).mean())
    x["ma50_lag10"] = c.transform(lambda s: s.rolling(50, min_periods=50).mean().shift(10))
    x["high60"] = g["high"].transform(lambda s: s.rolling(60, min_periods=48).max())
    x["drawdown60"] = x["close"] / x["high60"] - 1.0
    x["mom20_ra"] = x["ret20"] / x["vol20"].replace(0.0, np.nan)
    x["mom60_ra"] = x["ret60"] / (x["vol60"] * np.sqrt(3.0)).replace(0.0, np.nan)

    by_date = x.groupby("trade_date", sort=False, observed=True)
    x["rank20"] = by_date["mom20_ra"].rank(method="average", pct=True, ascending=True)
    x["rank60"] = by_date["mom60_ra"].rank(method="average", pct=True, ascending=True)
    x["rank_drawdown"] = by_date["drawdown60"].rank(method="average", pct=True, ascending=True)
    x["priority"] = (0.38 * x["rank20"] + 0.42 * x["rank60"] + 0.20 * x["rank_drawdown"]).fillna(-1e6)
    return x


def _signals(df: pd.DataFrame):
    x = df.copy()
    rising = (x["close"] > x["ma50"]) & (x["ma50"] > x["ma50_lag10"]) & (x["ma20"] > x["ma50"])
    strength = (x["ret20"] > 0.015) & (x["ret60"] > 0.08) & (x["mom20_ra"] > 0) & (x["mom60_ra"] > 0)
    controlled_risk = (x["drawdown60"] > -0.22) & (x["vol60"] < 0.075)
    buy = (rising & strength & controlled_risk & (x["priority"] >= 0.68)).fillna(False)
    sell = ((x["close"] < x["ma20"] * 0.975) | (x["drawdown60"] < -0.16) | (x["close"] < x["ma50"] * 0.94)).fillna(
        False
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
