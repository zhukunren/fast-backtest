"""Overnight drift with same-day price acceptance in a medium-term uptrend."""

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
    "name": "goal_2024_3x3_seed123",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "hypothesis": "A persistent positive overnight price drift that is accepted by same-day trading may identify demand-led leaders before the full trend is reflected in close-to-close returns.",
    "universe_assumption": {"source": "runtime"},
    "expected_market_regimes": ["rotating leadership with persistent overnight demand"],
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "Rank overnight drift and intraday acceptance while requiring a positive medium-term price structure.",
        "buy_logic": "Buy only when multiweek overnight drift and gap persistence are positive, the current open gap is moderate, and price closes above the open in an established uptrend.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by = df.groupby("stock_code", sort=False, observed=True)
    close = df["close"].astype(float)
    open_ = df["open"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    volume = df["volume"].astype(float)
    prior_close = by["close"].shift(1).astype(float)
    overnight = open_ / prior_close - 1.0
    intraday = close / open_ - 1.0
    overnight20 = overnight.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(20, min_periods=16).sum()
    )
    overnight_positive_share20 = (
        (overnight > 0).groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(20, min_periods=16).mean())
    )
    ma20 = by["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    ma60 = by["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma60_lag = by["close"].transform(lambda s: s.shift(10).rolling(60, min_periods=45).mean())
    ret5 = by["close"].pct_change(5)
    ret20 = by["close"].pct_change(20)
    ret60 = by["close"].pct_change(60)
    volume_mean20 = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).mean())
    volume_ratio = volume / volume_mean20.replace(0, np.nan)
    close_location = (close - low) / (high - low).replace(0, np.nan)
    overnight_rank = overnight20.groupby(df["trade_date"], sort=False).rank(pct=True, method="average")
    ret60_rank = ret60.groupby(df["trade_date"], sort=False).rank(pct=True, method="average")
    out["prior_close"] = prior_close
    out["overnight"] = overnight
    out["overnight20"] = overnight20
    out["overnight_positive_share20"] = overnight_positive_share20
    out["overnight_rank"] = overnight_rank
    out["intraday"] = intraday
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["ma60_lag"] = ma60_lag
    out["ret5"] = ret5
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["ret60_rank"] = ret60_rank
    out["volume_ratio"] = volume_ratio
    out["close_location"] = close_location
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    trend = (out["close"] > out["ma20"]) & (out["ma20"] > out["ma60"]) & (out["ma60"] > out["ma60_lag"])
    overnight_demand = (
        (out["overnight20"] > 0.04) & (out["overnight_positive_share20"] > 0.60) & (out["overnight_rank"] > 0.82)
    )
    moderate_gap = out["overnight"].between(-0.025, 0.008)
    acceptance = (out["intraday"] > 0.018) & (out["close_location"] > 0.80)
    participation = out["volume_ratio"].between(0.80, 2.8)
    buy = (
        trend
        & overnight_demand
        & moderate_gap
        & acceptance
        & participation
        & (out["ret20"] > 0.05)
        & (out["ret60_rank"] > 0.75)
    )
    sell = (out["close"] < out["ma20"] * 0.97) | ((out["close"] < out["ma60"]) & (out["ret20"] < -0.02))
    out["candidate_priority"] = (
        out["overnight_rank"].fillna(0.0) * 0.35
        + out["ret60_rank"].fillna(0.0) * 0.25
        + out["overnight20"].clip(-0.2, 0.4).fillna(-1.0) * 0.20
        + out["intraday"].clip(-0.05, 0.08).fillna(-1.0) * 0.15
        + out["close_location"].fillna(0.0) * 0.05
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
