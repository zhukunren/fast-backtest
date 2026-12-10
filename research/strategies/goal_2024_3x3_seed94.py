"""OHLCV-derived accumulation-flow improvement within medium-term uptrends."""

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
    "name": "goal_2024_3x3_seed94",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "hypothesis": "In rising medium-term trends, sustained positive close-location-weighted volume flow and a fresh improvement in accumulation pressure can identify leaders before they reach a new price-range high.",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "A single-family cross-sectional momentum strategy ranks OHLCV-derived accumulation pressure rather than price breakouts, gaps or moving-average crossovers; a simpler alternative is positive 20-session money flow alone.",
        "buy_logic": "Require a rising 60/120-session price trend, positive and improving 20-session close-location-weighted volume flow versus the 60-session flow baseline, and a positive close with adequate cross-sectional relative strength.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by = df.groupby("stock_code", sort=False, observed=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    open_ = pd.to_numeric(df["open"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    volume = pd.to_numeric(df["volume"], errors="coerce")
    prior_close = by["close"].shift(1).astype(float)
    ma20 = by["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    ma30 = by["close"].transform(lambda s: s.rolling(30, min_periods=24).mean())
    ma60 = by["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma120 = by["close"].transform(lambda s: s.rolling(120, min_periods=90).mean())
    ma60_lag = by["close"].transform(lambda s: s.shift(15).rolling(60, min_periods=45).mean())
    ma120_lag = by["close"].transform(lambda s: s.shift(30).rolling(120, min_periods=90).mean())
    ret1 = by["close"].pct_change()
    ret5 = by["close"].pct_change(5)
    ret20 = by["close"].pct_change(20)
    ret60 = by["close"].pct_change(60)
    day_range = (high - low).replace(0, np.nan)
    close_location = (close - low) / day_range
    money_flow_multiplier = ((close - low) - (high - close)) / day_range
    money_flow_volume = money_flow_multiplier * volume
    mfv20 = money_flow_volume.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(20, min_periods=16).sum()
    )
    volume20 = by["volume"].transform(lambda s: s.rolling(20, min_periods=16).sum())
    cmf20 = mfv20 / volume20.replace(0, np.nan)
    mfv60 = money_flow_volume.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(60, min_periods=45).sum()
    )
    volume60 = by["volume"].transform(lambda s: s.rolling(60, min_periods=45).sum())
    cmf60 = mfv60 / volume60.replace(0, np.nan)
    cmf20_lag5 = cmf20.groupby(df["stock_code"], sort=False).shift(5)
    volume_mean20 = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).mean())
    above20 = (close > ma20).where(ma20.notna())
    breadth_by_date = above20.groupby(df["trade_date"], sort=False).mean().sort_index()
    breadth20 = df["trade_date"].map(breadth_by_date)
    breadth_change5_by_date = breadth_by_date - breadth_by_date.shift(5)
    breadth_change5 = df["trade_date"].map(breadth_change5_by_date)
    cmf_rank = cmf20.groupby(df["trade_date"], sort=False).rank(pct=True, method="average")
    ret20_rank = ret20.groupby(df["trade_date"], sort=False).rank(pct=True, method="average")
    ret60_rank = ret60.groupby(df["trade_date"], sort=False).rank(pct=True, method="average")
    peak60_prior = by["close"].transform(lambda s: s.shift(1).rolling(60, min_periods=45).max())
    out["prior_close"] = prior_close
    out["ma20"] = ma20
    out["ma30"] = ma30
    out["ma60"] = ma60
    out["ma120"] = ma120
    out["ma60_lag"] = ma60_lag
    out["ma120_lag"] = ma120_lag
    out["ret5"] = ret5
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["cmf20"] = cmf20
    out["cmf60"] = cmf60
    out["cmf20_lag5"] = cmf20_lag5
    out["cmf_rank"] = cmf_rank
    out["ret20_rank"] = ret20_rank
    out["ret60_rank"] = ret60_rank
    out["volume_ratio"] = volume / volume_mean20.replace(0, np.nan)
    out["breadth20"] = breadth20
    out["breadth_change5"] = breadth_change5
    out["peak60_prior"] = peak60_prior
    out["close_location"] = close_location
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    trend = (
        (out["close"] > out["ma60"])
        & (out["ma60"] > out["ma120"])
        & (out["ma60"] > out["ma60_lag"] * 1.015)
        & (out["ma120"] > out["ma120_lag"])
        & (out["ret60"] > 0.08)
    )
    broad = out["breadth20"] > 0.53
    flow_accumulation = (
        (out["cmf20"] > 0.06)
        & (out["cmf20"] > out["cmf60"])
        & ((out["cmf20"] - out["cmf20_lag5"]) > 0.04)
        & (out["cmf_rank"] > 0.68)
    )
    price_confirmation = (
        (out["close"] > out["ma20"])
        & (out["close"] > out["open"] * 1.006)
        & (out["close"] > out["prior_close"])
        & (out["ret5"] > 0.015)
        & (out["close_location"] > 0.62)
    )
    participation = out["volume_ratio"].between(0.87, 2.8)
    rank_consistency = out["cmf_rank"] >= out["ret20_rank"] - 0.08
    buy = (
        trend
        & broad
        & (out["breadth_change5"] > -0.05)
        & flow_accumulation
        & price_confirmation
        & participation
        & rank_consistency
    )
    sell = (
        (out["close"] < out["ma30"])
        | ((out["close"] < out["ma60"]) & (out["ret20"] < -0.02))
        | (out["close"] < out["peak60_prior"] * 0.85)
    )
    out["candidate_priority"] = (
        out["ret60_rank"].fillna(0) * 0.30
        + out["cmf_rank"].fillna(0) * 0.25
        + out["cmf20"].clip(-1, 1).fillna(-1) * 0.20
        + out["breadth20"].fillna(0) * 0.12
        + out["close_location"].fillna(0) * 0.13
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
