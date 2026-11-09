"""Expansion-day continuation after a short, lower-volume consolidation."""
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
    "name": "goal_2024_3x3_seed59_expansion_compression_rebreak",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share_growth_board", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "A stock that expands at least ten percent, consolidates for one to three sessions on contracted volume without losing the event-day structure, and then closes back near the event high may continue in a broad market.",
    "alternative": "A lower event threshold with a longer consolidation window could capture more setups but may dilute event quality.",
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by_stock = df.groupby("stock_code", sort=False, observed=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    volume = pd.to_numeric(df["volume"], errors="coerce")
    r1 = by_stock["close"].pct_change(1)
    r2 = by_stock["close"].pct_change(2)
    r20 = by_stock["close"].pct_change(20)
    day_range = (high - low).where((high - low) > 0)
    close_location = (close - low) / day_range
    prior_r1 = r1.groupby(df["stock_code"], sort=False).shift(1)
    event = (r1 >= 0.10) & (prior_r1 < 0.10)
    event_id = event.astype("int64").groupby(df["stock_code"], sort=False).cumsum()
    bar_number = df.groupby("stock_code", sort=False).cumcount().astype(float)
    last_event_bar = bar_number.where(event).groupby(df["stock_code"], sort=False).ffill()
    age = bar_number - last_event_bar
    event_close = close.where(event).groupby(df["stock_code"], sort=False).ffill()
    event_high = high.where(event).groupby(df["stock_code"], sort=False).ffill()
    event_volume = volume.where(event).groupby(df["stock_code"], sort=False).ffill()

    event_segment = [df["stock_code"], event_id]
    cumulative_volume = volume.groupby(event_segment, sort=False).cumsum()
    completed_post_event_volume = cumulative_volume - volume - event_volume
    completed_consolidation_days = (age - 1.0).clip(lower=0.0)
    post_event_volume_mean = completed_post_event_volume / completed_consolidation_days.replace(0.0, np.nan)

    ma20 = by_stock["close"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    ma50 = by_stock["close"].transform(lambda s: s.rolling(50, min_periods=50).mean())
    prior_high2 = by_stock["high"].transform(lambda s: s.rolling(2, min_periods=2).max().shift(1))
    prior_peak15 = by_stock["close"].transform(lambda s: s.rolling(15, min_periods=12).max().shift(1))
    breadth_src = pd.DataFrame(
        {"trade_date": df["trade_date"], "above20": (close > ma20).astype(float), "r1": r1}
    )
    breadth = breadth_src.groupby("trade_date", sort=False).agg(
        breadth20=("above20", "mean"), median_r1=("r1", "median")
    )
    breadth["breadth_delta5"] = breadth["breadth20"] - breadth["breadth20"].shift(5)
    r20_rank = pd.Series(r20, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)

    out["r1"] = r1.to_numpy()
    out["r2"] = r2.to_numpy()
    out["r20"] = r20.to_numpy()
    out["event"] = event.to_numpy()
    out["event_age"] = age.to_numpy()
    out["event_close"] = event_close.to_numpy()
    out["event_high"] = event_high.to_numpy()
    out["event_volume"] = event_volume.to_numpy()
    out["post_event_volume_mean"] = post_event_volume_mean.to_numpy()
    out["event_close_return"] = (close / event_close - 1.0).to_numpy()
    out["event_high_gap"] = (close / event_high - 1.0).to_numpy()
    out["ma20"] = ma20.to_numpy()
    out["ma50"] = ma50.to_numpy()
    out["prior_high2"] = prior_high2.to_numpy()
    out["drawdown15"] = (close / prior_peak15 - 1.0).to_numpy()
    out["close_location"] = close_location.to_numpy()
    out["breadth20"] = df["trade_date"].map(breadth["breadth20"]).to_numpy()
    out["breadth_delta5"] = df["trade_date"].map(breadth["breadth_delta5"]).to_numpy()
    out["median_r1"] = df["trade_date"].map(breadth["median_r1"]).to_numpy()
    out["r20_rank"] = r20_rank.to_numpy()
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    close = pd.to_numeric(out["close"], errors="coerce")
    breadth_ok = (out["breadth20"] >= 0.50) & (out["breadth_delta5"] >= -0.02)
    trend = (close > out["ma20"]) & (out["ma20"] > out["ma50"]) & (out["r20"] > 0.04)
    consolidation = (
        out["event_age"].between(2, 4)
        & (out["event_close_return"] >= -0.06)
        & (out["event_close_return"] <= 0.12)
        & (out["event_high_gap"] >= -0.04)
        & (out["post_event_volume_mean"] <= out["event_volume"] * 0.72)
        & (close >= out["ma20"] * 0.95)
    )
    rebreak = (close >= out["event_high"] * 0.97) & (close > out["prior_high2"]) & (out["r1"] > 0)
    buy = (breadth_ok & trend & consolidation & rebreak & (out["close_location"] > 0.72)).fillna(False).astype(bool)
    event_failure = close < out["event_close"] * 0.94
    trend_failure = (close < out["ma20"]) & (out["r2"] < 0)
    peak_failure = out["drawdown15"] <= -0.14
    sell = (event_failure | trend_failure | peak_failure).fillna(False).astype(bool)
    out["candidate_priority"] = (
        0.36 * out["r20_rank"].fillna(0.0)
        + 0.24 * out["breadth20"].fillna(0.0)
        + 0.20 * out["close_location"].fillna(0.0)
        + 0.12 * out["event_close_return"].clip(-0.1, 0.2).fillna(0.0)
        + 0.08 * out["event_high_gap"].clip(-0.1, 0.05).fillna(0.0)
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
