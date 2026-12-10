"""Layered TopN blend of one gap-continuation candidate and slow low-vol trend breaks."""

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
    "name": "goal_2024_3x3_seed69",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "hypothesis": "Preserve one daily strong gap/volume/trend continuation candidate for right-tail potential, while filling the remaining TopN opportunities with low-volatility efficient slow trends at their first medium-term breakout.",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "A deterministic priority-layered blend caps the gap continuation family at one candidate per date and ranks slow low-volatility trend breaks in the remaining 3x3 TopN slots; a slower alternative is slow-trend-only.",
        "buy_logic": "B family selects at most the strongest daily gap-up, high-volume breakout in a rising trend. A family selects low-volatility efficient 20/60/120-session trends on their first 40-session closing-high cross.",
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
    ma60 = by["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma120 = by["close"].transform(lambda s: s.rolling(120, min_periods=90).mean())
    ma60_lag = by["close"].transform(lambda s: s.shift(20).rolling(60, min_periods=45).mean())
    ma120_lag = by["close"].transform(lambda s: s.shift(40).rolling(120, min_periods=90).mean())
    high20 = by["high"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).max())
    prior_high20 = by["high"].transform(lambda s: s.shift(2).rolling(20, min_periods=16).max())
    high40 = by["high"].transform(lambda s: s.shift(1).rolling(40, min_periods=32).max())
    prior_high40 = by["high"].transform(lambda s: s.shift(2).rolling(40, min_periods=32).max())
    peak60_prior = by["close"].transform(lambda s: s.shift(1).rolling(60, min_periods=45).max())
    ret1 = by["close"].pct_change()
    ret20 = by["close"].pct_change(20)
    ret60 = by["close"].pct_change(60)
    ret120 = by["close"].pct_change(120)
    path60 = (
        close.groupby(df["stock_code"], sort=False)
        .diff()
        .abs()
        .groupby(df["stock_code"], sort=False)
        .transform(lambda s: s.rolling(60, min_periods=45).sum())
    )
    efficiency60 = (close - by["close"].shift(60)).abs() / path60.replace(0, np.nan)
    vol40 = ret1.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(40, min_periods=32).std())
    volume_mean = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).mean())
    volume_std = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).std())
    volume_cv20 = volume_std / volume_mean.replace(0, np.nan)
    volume_ratio = volume / volume_mean.replace(0, np.nan)
    above20 = (close > ma20).where(ma20.notna())
    breadth_by_date = above20.groupby(df["trade_date"], sort=False).mean().sort_index()
    breadth20 = df["trade_date"].map(breadth_by_date)
    ret60_rank = ret60.groupby(df["trade_date"], sort=False).rank(pct=True, method="average")
    out["prior_close"] = prior_close
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["ma120"] = ma120
    out["ma60_lag"] = ma60_lag
    out["ma120_lag"] = ma120_lag
    out["high20"] = high20
    out["prior_high20"] = prior_high20
    out["high40"] = high40
    out["prior_high40"] = prior_high40
    out["peak60_prior"] = peak60_prior
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["ret120"] = ret120
    out["efficiency60"] = efficiency60
    out["vol40"] = vol40
    out["volume_cv20"] = volume_cv20
    out["volume_ratio"] = volume_ratio
    out["gap_return"] = open_ / prior_close.replace(0, np.nan) - 1
    out["breadth20"] = breadth20
    out["ret60_rank"] = ret60_rank
    out["close_location"] = (close - low) / (high - low).replace(0, np.nan)
    out["ma20_gap"] = close / ma20.replace(0, np.nan) - 1
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    broad = out["breadth20"] > 0.54
    aligned_trend = (
        (out["close"] > out["ma20"])
        & (out["ma20"] > out["ma60"])
        & (out["ma60"] > out["ma120"])
        & (out["ma60"] > out["ma60_lag"] * 1.01)
        & (out["ret60"] > 0.08)
    )

    # B: strong gap continuation. A daily cross-section rank caps it at one stock-date.
    b_raw = (
        broad
        & aligned_trend
        & (out["gap_return"].between(0.025, 0.06))
        & (out["close"] > out["high20"])
        & (out["prior_close"] <= out["prior_high20"])
        & (out["close"] > out["open"])
        & (out["close"] > out["prior_close"] * 1.05)
        & (out["close_location"] > 0.85)
        & out["volume_ratio"].between(1.8, 4.2)
        & (out["ret60_rank"] > 0.90)
        & (out["ret60"] > 0.18)
    )
    b_strength = (
        out["ret60_rank"].fillna(0) * 0.45
        + out["ret60"].clip(-0.2, 0.8).fillna(-1) * 0.25
        + out["gap_return"].clip(0, 0.1).fillna(0) * 1.2
        + out["close_location"].fillna(0) * 0.15
    )
    b_rank = b_strength.where(b_raw).groupby(out["trade_date"], sort=False).rank(method="first", ascending=False)
    b_family = b_raw & (b_rank <= 1)

    # A: low-volatility slow trend first breakout. The B stock-date is excluded.
    a_raw = (
        broad
        & aligned_trend
        & (out["ret120"] > 0.25)
        & (out["efficiency60"] > 0.36)
        & (out["vol40"] < 0.038)
        & (out["volume_cv20"] < 1.5)
        & (out["close"] > out["high40"])
        & (out["prior_close"] <= out["prior_high40"])
        & out["gap_return"].between(-0.025, 0.03)
        & out["volume_ratio"].between(0.65, 1.8)
        & (out["ma20_gap"] < 0.14)
    )
    a_family = a_raw & ~b_family
    buy = a_family | b_family

    # Shared, observable price failure exits: intermediate trend loss or wide peak drawdown.
    sell = (out["close"] < out["ma60"]) | (out["close"] < out["peak60_prior"] * 0.85)
    a_priority = (
        2.20
        + out["efficiency60"].clip(0, 1).fillna(0) * 0.25
        + out["ret120"].clip(-0.2, 0.8).fillna(-1) * 0.18
        + out["breadth20"].fillna(0) * 0.12
        - out["vol40"].clip(upper=0.1).fillna(0.1) * 0.45
        - out["volume_cv20"].clip(0, 5).fillna(5) * 0.015
    )
    b_priority = 3.05 + b_strength.fillna(0) * 0.25
    out["candidate_priority"] = np.where(b_family, b_priority, a_priority)
    out["signal_family"] = np.where(b_family, 2.0, np.where(a_family, 1.0, 0.0))
    return buy.fillna(False), sell.fillna(False), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _signals)
