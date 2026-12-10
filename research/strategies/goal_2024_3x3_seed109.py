"""Trend acceleration following an orderly short pause."""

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
    "name": "goal_2024_3x3_seed109",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "hypothesis": "Stocks with strong medium-term trend and an orderly pause may resume faster than the broad opportunity set.",
    "universe_assumption": {"source": "runtime"},
    "expected_market_regimes": ["positive trend with rotating leaders"],
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "Rank medium-term trend acceleration while requiring a brief pause and renewed price expansion.",
        "buy_logic": "Rising 20/60 day structure, moderate 5 day pause, then close through the prior 5 day high with a firm close location.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False, observed=True)
    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    ma10 = grouped["close"].transform(lambda s: s.rolling(10, min_periods=8).mean())
    ma20 = grouped["close"].transform(lambda s: s.rolling(20, min_periods=15).mean())
    ma60 = grouped["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ret1 = grouped["close"].pct_change(1)
    ret5 = grouped["close"].pct_change(5)
    ret20 = grouped["close"].pct_change(20)
    ret60 = grouped["close"].pct_change(60)
    prior_high5 = grouped["high"].transform(lambda s: s.shift(1).rolling(5, min_periods=4).max())
    prior_low5 = grouped["low"].transform(lambda s: s.shift(1).rolling(5, min_periods=4).min())
    close_location = (close - low) / (high - low).replace(0, np.nan)
    out["ma10"] = ma10
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["ret1"] = ret1
    out["ret5"] = ret5
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["prior_high5"] = prior_high5
    out["prior_low5"] = prior_low5
    out["close_location"] = close_location
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    trend = (out["close"] > out["ma20"]) & (out["ma20"] > out["ma60"]) & (out["ret60"] > 0.10)
    pause = out["ret5"].between(-0.045, 0.035) & (out["close"] > out["prior_low5"] * 0.96)
    resume = (out["close"] > out["prior_high5"]) & (out["ret1"] > 0.008) & (out["close_location"] > 0.68)
    buy = trend & pause & resume & (out["ret20"] > 0.03)
    sell = (out["close"] < out["ma10"] * 0.985) | (out["close"] < out["ma20"] * 0.955)
    out["candidate_priority"] = (
        out["ret20"].fillna(-1.0) * 0.55
        + out["ret60"].fillna(-1.0) * 0.25
        + out["ret1"].clip(-0.05, 0.08).fillna(-1.0) * 1.2
        + out["close_location"].fillna(0.0) * 0.08
    )
    return buy.fillna(False), sell.fillna(False), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _signals)
