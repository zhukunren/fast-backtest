"""Breadth-gated blend of pullback breakouts and short-term oversold reclaims."""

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
    "name": "goal_2024_3x3_seed49",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "hypothesis": "Combine two distinct breadth-confirmed trend entry events: continuation after a prior MA20 pullback and five-session breakout, plus first MA5 recovery after a recent short oversold episode.",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "Two mutually exclusive breadth and trend families share a conservative price-based failure exit; a single-family alternative is the MA5 recovery setup.",
        "buy_logic": "The higher-priority family buys an oversold two-to-five-session pullback reclaiming MA5 in improving breadth. The secondary family buys a five-session high break after a prior pullback under stronger breadth.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by = df.groupby("stock_code", sort=False, observed=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    volume = pd.to_numeric(df["volume"], errors="coerce")
    prior_close = by["close"].shift(1).astype(float)
    ma5 = by["close"].transform(lambda s: s.rolling(5, min_periods=4).mean())
    ma10 = by["close"].transform(lambda s: s.rolling(10, min_periods=8).mean())
    ma20 = by["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    ma50 = by["close"].transform(lambda s: s.rolling(50, min_periods=40).mean())
    ma60 = by["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma120 = by["close"].transform(lambda s: s.rolling(120, min_periods=90).mean())
    prior_ma5 = ma5.groupby(df["stock_code"], sort=False).shift(1)
    ma60_lag = by["close"].transform(lambda s: s.shift(15).rolling(60, min_periods=45).mean())
    prior_high = by["high"].shift(1).astype(float)
    prior_high5 = by["high"].transform(lambda s: s.shift(1).rolling(5, min_periods=4).max())
    prior_high5_lag = by["high"].transform(lambda s: s.shift(2).rolling(5, min_periods=4).max())
    prior_peak15 = by["close"].transform(lambda s: s.shift(1).rolling(15, min_periods=10).max())
    prior_peak10 = by["close"].transform(lambda s: s.shift(1).rolling(10, min_periods=7).max())
    trough5 = by["close"].transform(lambda s: s.rolling(5, min_periods=4).min())
    ret1 = by["close"].pct_change()
    ret2 = by["close"].pct_change(2)
    ret5 = by["close"].pct_change(5)
    ret20 = by["close"].pct_change(20)
    ret60 = by["close"].pct_change(60)
    prior_ret2 = ret2.groupby(df["stock_code"], sort=False).shift(1)
    vol20_mean = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    above20 = (close > ma20).where(ma20.notna())
    date_breadth = above20.groupby(df["trade_date"], sort=False).mean().sort_index()
    date_breadth_delta = date_breadth - date_breadth.shift(5)
    breadth = df["trade_date"].map(date_breadth)
    breadth_delta5 = df["trade_date"].map(date_breadth_delta)
    ret20_rank = ret20.groupby(df["trade_date"], sort=False).rank(pct=True, method="average")
    pullback_distance = close / ma20.replace(0, np.nan) - 1
    prior_pullback_band = pullback_distance.between(-0.06, 0.035).astype(float).where(ma20.notna())
    had_pullback = prior_pullback_band.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.shift(1).rolling(8, min_periods=3).max()
    )
    out["prior_close"] = prior_close
    out["prior_high"] = prior_high
    out["ma5"] = ma5
    out["ma10"] = ma10
    out["ma20"] = ma20
    out["ma50"] = ma50
    out["ma60"] = ma60
    out["ma120"] = ma120
    out["prior_ma5"] = prior_ma5
    out["ma60_lag"] = ma60_lag
    out["prior_high5"] = prior_high5
    out["prior_high5_lag"] = prior_high5_lag
    out["prior_peak15"] = prior_peak15
    out["prior_peak10"] = prior_peak10
    out["trough5"] = trough5
    out["ret2"] = ret2
    out["prior_ret2"] = prior_ret2
    out["ret5"] = ret5
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["volume_ratio"] = volume / vol20_mean.replace(0, np.nan)
    out["breadth"] = breadth
    out["breadth_delta5"] = breadth_delta5
    out["ret20_rank"] = ret20_rank
    out["had_pullback"] = had_pullback
    out["pullback5_from_peak10"] = trough5 / prior_peak10.replace(0, np.nan) - 1
    out["close_location"] = (close - low) / (high - low).replace(0, np.nan)
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    improving_market = (out["breadth"] >= 0.54) & (out["breadth_delta5"] >= 0)
    medium_trend = (
        (out["close"] > out["ma50"])
        & (out["ma20"] > out["ma50"])
        & (out["ma60"] > out["ma120"])
        & (out["ma60"] > out["ma60_lag"])
        & (out["ret20"] > 0.02)
    )

    # Family R: recent oversold pullback followed by its first short-average reclaim.
    reclaim_family = (
        improving_market
        & medium_trend
        & ((out["prior_ret2"] <= -0.025) | (out["pullback5_from_peak10"] <= -0.06))
        & (out["close"] > out["ma5"])
        & (out["prior_close"] <= out["ma5"].groupby(out["stock_code"], sort=False).shift(1))
        & (out["ret2"] > 0.005)
        & (out["ret5"] > -0.015)
        & (out["close_location"] > 0.65)
    )

    # Family B: prior pullback and the first close over the five-session ceiling in strong breadth.
    breakout_raw = (
        (out["breadth"] > 0.581)
        & medium_trend
        & (out["close"] > out["ma20"])
        & (out["close"] > out["ma5"])
        & (out["had_pullback"] > 0)
        & (out["close"] > out["prior_high5"])
        & (out["prior_close"] <= out["prior_high5_lag"])
        & (out["ret20"] > 0.04)
        & (out["close_location"] > 0.75)
        & out["volume_ratio"].between(1.0, 3.5)
    )
    # Resolve overlaps once: reclaim events own the stock-date; the breakout family
    # is a separate fallback candidate, so no stock-date can consume two slots.
    breakout_family = breakout_raw & ~reclaim_family
    buy = reclaim_family | breakout_family

    failed_short_recovery = (out["close"] < out["ma10"]) & (out["ret2"] < -0.01) & (out["ret20"] < 0.08)
    broken_medium_trend = (out["close"] < out["ma20"]) & (out["ret5"] < 0)
    sell = failed_short_recovery | broken_medium_trend | (out["close"] < out["ma50"])

    reclaim_priority = (
        2.10
        + out["ret20_rank"].fillna(0) * 0.28
        + out["breadth"].fillna(0) * 0.22
        + out["ret2"].clip(-0.08, 0.08).fillna(0) * 0.75
    )
    breakout_priority = (
        1.65
        + out["ret60"].clip(-0.2, 0.8).fillna(-1) * 0.30
        + out["ret20_rank"].fillna(0) * 0.40
        + out["close_location"].fillna(0) * 0.12
    )
    out["candidate_priority"] = np.where(reclaim_family, reclaim_priority, breakout_priority)
    out["signal_family"] = np.where(reclaim_family, 1.0, np.where(breakout_family, 2.0, 0.0))
    return buy.fillna(False), sell.fillna(False), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _signals)
