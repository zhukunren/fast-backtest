"""Volume-weighted trend support reclaim in established leaders."""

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
    "name": "goal_2024_3x3_seed114_vwma_support_reclaim",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "In a long-term rising leader, a short pullback through a volume-weighted 20-session equilibrium that quickly reclaims the VWMA and nearby highs may provide a more informative support test than a price-only average.",
    "alternative": "A longer 30-session VWMA could represent slower-holder cost basis but respond later to trend changes.",
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by_stock = df.groupby("stock_code", sort=False, observed=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    volume = pd.to_numeric(df["volume"], errors="coerce")
    r1 = by_stock["close"].pct_change(1)
    r5 = by_stock["close"].pct_change(5)
    r20 = by_stock["close"].pct_change(20)
    r60 = by_stock["close"].pct_change(60)
    vol_sum20 = volume.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(20, min_periods=16).sum())
    value_sum20 = (
        (close * volume).groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(20, min_periods=16).sum())
    )
    vwma20 = value_sum20 / vol_sum20.replace(0.0, np.nan)
    prev_close = by_stock["close"].shift(1)
    prev_vwma20 = vwma20.groupby(df["stock_code"], sort=False).shift(1)
    ma60 = by_stock["close"].transform(lambda s: s.rolling(60, min_periods=50).mean())
    ma120 = by_stock["close"].transform(lambda s: s.rolling(120, min_periods=100).mean())
    ma60_lag20 = ma60.groupby(df["stock_code"], sort=False).shift(20)
    prior_peak30 = by_stock["close"].transform(lambda s: s.shift(1).rolling(30, min_periods=24).max())
    prior_high2 = by_stock["high"].transform(lambda s: s.shift(1).rolling(2, min_periods=2).max())
    under_vwma_prev5 = (
        (close < vwma20)
        .astype(float)
        .groupby(df["stock_code"], sort=False)
        .transform(lambda s: s.shift(1).rolling(5, min_periods=4).max())
    )
    prior_peak20 = by_stock["close"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).max())
    volume_mean20_prior = by_stock["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    day_range = (high - low).where((high - low) > 0.0)
    close_location = (close - low) / day_range
    r60_rank = pd.Series(r60, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)
    breadth_source = pd.DataFrame({"trade_date": df["trade_date"], "above60": (close > ma60).astype(float), "r1": r1})
    breadth = breadth_source.groupby("trade_date", sort=False).agg(
        breadth60=("above60", "mean"), median_r1=("r1", "median")
    )
    breadth["breadth_delta5"] = breadth["breadth60"] - breadth["breadth60"].shift(5)
    out["r1"] = r1.to_numpy()
    out["r5"] = r5.to_numpy()
    out["r20"] = r20.to_numpy()
    out["r60"] = r60.to_numpy()
    out["vwma20"] = vwma20.to_numpy()
    out["prev_vwma20"] = prev_vwma20.to_numpy()
    out["prev_close"] = prev_close.to_numpy()
    out["ma60"] = ma60.to_numpy()
    out["ma120"] = ma120.to_numpy()
    out["ma60_slope20"] = (ma60 / ma60_lag20 - 1.0).to_numpy()
    out["under_vwma_prev5"] = under_vwma_prev5.to_numpy()
    out["prior_high2"] = prior_high2.to_numpy()
    out["pullback30"] = (close / prior_peak30 - 1.0).to_numpy()
    out["drawdown20"] = (close / prior_peak20 - 1.0).to_numpy()
    out["volume_ratio"] = (volume / volume_mean20_prior.replace(0.0, np.nan)).to_numpy()
    out["close_location"] = close_location.to_numpy()
    out["r60_rank"] = r60_rank.to_numpy()
    out["breadth60"] = df["trade_date"].map(breadth["breadth60"]).to_numpy()
    out["breadth_delta5"] = df["trade_date"].map(breadth["breadth_delta5"]).to_numpy()
    out["median_r1"] = df["trade_date"].map(breadth["median_r1"]).to_numpy()
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    close = pd.to_numeric(out["close"], errors="coerce")
    market_ok = (out["breadth60"] >= 0.50) & (out["breadth_delta5"] > -0.02)
    trend = (
        (close > out["vwma20"])
        & (out["vwma20"] > out["ma60"])
        & (out["ma60"] > out["ma120"])
        & (out["ma60_slope20"] > 0)
        & (out["r60"] > 0.08)
    )
    leader = (out["r60_rank"] >= 0.75) & (out["r20"] > 0.02)
    recent_support_test = (out["under_vwma_prev5"] >= 1.0) & out["pullback30"].between(-0.12, -0.015)
    reclaim = (
        (close > out["vwma20"])
        & (out["prev_close"] <= out["prev_vwma20"])
        & (close > out["prior_high2"])
        & (out["r1"] > 0)
        & (out["close_location"] > 0.72)
        & (out["volume_ratio"] > 0.9)
    )
    buy = (market_ok & trend & leader & recent_support_test & reclaim).fillna(False).astype(bool)
    flow_failure = (close < out["vwma20"]) & (out["r5"] < 0)
    long_failure = (close < out["ma60"]) | (out["ma60_slope20"] < 0)
    peak_failure = out["drawdown20"] <= -0.16
    sell = (flow_failure | long_failure | peak_failure).fillna(False).astype(bool)
    out["candidate_priority"] = (
        0.42 * out["r60_rank"].fillna(0.0)
        + 0.24 * out["ma60_slope20"].clip(-0.2, 0.2).fillna(0.0)
        + 0.18 * out["close_location"].fillna(0.0)
        + 0.10 * out["volume_ratio"].clip(0.0, 3.0).fillna(0.0)
        + 0.06 * out["pullback30"].clip(-0.15, 0.0).fillna(-0.15)
    )
    return buy, sell, out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _signals)
