"""Gap-failure repair with a strengthening medium-term price structure.

The rule buys only after a material opening dislocation has been rejected
intraday and the close has recovered the prior close. The daily OHLCV panel
cannot show the exact intraday path, so close-location and recovery thresholds
are used as a conservative observable proxy. A rising intermediate trend is
required to avoid treating every falling-knife bounce as accumulation.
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
    "name": "goal_2024_3x3_gap_failure_repair",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "显著低开后盘中拒绝下探、收盘收复昨收且中期结构改善，代表抛压被吸收；用修复强度和趋势质量排序。",
    "alternative": "单独买入缺口回补不要求趋势确认，信号更多但更易落入下跌反弹；本规则优先要求价格结构转强。",
}


def _build_features(df: pd.DataFrame) -> pd.DataFrame:
    x = df.copy()
    grouped = x.groupby("stock_code", sort=False, observed=True)
    close = grouped["close"]
    x["previous_close"] = close.shift(1)
    x["previous_high"] = grouped["high"].shift(1)
    x["ma20"] = close.transform(lambda s: s.rolling(20, min_periods=20).mean())
    x["ma50"] = close.transform(lambda s: s.rolling(50, min_periods=50).mean())
    x["ma50_prev10"] = grouped["close"].transform(lambda s: s.rolling(50, min_periods=50).mean().shift(10))
    x["ret20"] = close.transform(lambda s: s.pct_change(20))
    x["ret60"] = close.transform(lambda s: s.pct_change(60))
    x["volatility"] = close.transform(lambda s: s.pct_change().rolling(20, min_periods=15).std())
    x["volume_avg20"] = grouped["volume"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    day_range = (x["high"] - x["low"]).replace(0, np.nan)
    x["close_location"] = (x["close"] - x["low"]) / day_range
    x["gap_return"] = x["open"] / x["previous_close"] - 1.0
    x["recovery_return"] = x["close"] / x["previous_close"] - 1.0
    x["low_reclaim"] = x["close"] / x["low"] - 1.0
    event = (
        x["gap_return"].between(-0.085, -0.02)
        & (x["close"] > x["previous_high"])
        & (x["close_location"] > 0.82)
        & (x["low_reclaim"] > 0.04)
    )
    x["repair_event_prev"] = event.groupby(x["stock_code"], sort=False).shift(1).fillna(False)
    return x


def _build_signals(df: pd.DataFrame):
    x = df.copy()
    # Wait one full session after the failed gap, then require a second-day
    # continuation close above the repair candle's high before next-open entry.
    follow_through = x["repair_event_prev"] & (x["close"] > x["previous_high"])
    structure = (x["close"] > x["ma50"]) & (x["ma50"] > x["ma50_prev10"]) & (x["ma20"] > x["ma50"])
    activity = (x["volume"] > x["volume_avg20"] * 0.7) & (x["volume"] < x["volume_avg20"] * 3.0)
    buy = (follow_through & structure & activity & (x["ret20"] > 0.02) & (x["ret60"] > 0.08)).fillna(False)
    sell = (x["close"] < x["ma20"] * 0.96).fillna(False)
    x["priority"] = (
        (
            1.2 * x["recovery_return"]
            + 0.45 * x["ret20"]
            + 0.30 * x["ret60"]
            + 0.15 * x["close_location"]
            - 0.22 * x["volatility"]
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
        return compute_feature_batch(panel, _build_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _build_signals)
