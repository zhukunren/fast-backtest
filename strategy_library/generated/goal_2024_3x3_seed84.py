"""Accumulation-flow confirmation for range-bound trend leaders."""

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
    "name": "goal_2024_3x3_seed84_volume_accumulation_range_release",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "Persistent positive signed-volume balance during a contained price range can indicate accumulation; a first upper-range close on renewed volume may release an established trend leader.",
    "alternative": "A longer flow accumulation window could reduce turnover but react later to new leadership.",
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by_stock = df.groupby("stock_code", sort=False, observed=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    volume = pd.to_numeric(df["volume"], errors="coerce")
    daily_return = by_stock["close"].pct_change(1)
    r20 = by_stock["close"].pct_change(20)
    r60 = by_stock["close"].pct_change(60)
    ma20 = by_stock["close"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    ma60 = by_stock["close"].transform(lambda s: s.rolling(60, min_periods=50).mean())
    ma60_lag20 = ma60.groupby(df["stock_code"], sort=False).shift(20)
    prev_close = by_stock["close"].shift(1)
    prior_high20 = by_stock["high"].transform(lambda s: s.shift(1).rolling(20, min_periods=18).max())
    prior_low20 = by_stock["low"].transform(lambda s: s.shift(1).rolling(20, min_periods=18).min())
    signed_volume = volume * np.sign(daily_return.fillna(0.0))
    flow20 = signed_volume.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(20, min_periods=16).sum()
    ) / volume.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(20, min_periods=16).sum()).replace(
        0.0, np.nan
    )
    flow60 = signed_volume.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(60, min_periods=45).sum()
    ) / volume.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(60, min_periods=45).sum()).replace(
        0.0, np.nan
    )
    flow20_lag10 = flow20.groupby(df["stock_code"], sort=False).shift(10)
    volume_mean20_prior = by_stock["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    prior_peak20 = by_stock["close"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).max())
    day_range = (high - low).where((high - low) > 0.0)
    close_location = (close - low) / day_range
    r60_rank = pd.Series(r60, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)
    breadth_frame = pd.DataFrame(
        {"trade_date": df["trade_date"], "above60": (close > ma60).astype(float), "r1": daily_return}
    )
    breadth = breadth_frame.groupby("trade_date", sort=False).agg(
        breadth60=("above60", "mean"), median_r1=("r1", "median")
    )
    breadth["breadth_delta5"] = breadth["breadth60"] - breadth["breadth60"].shift(5)
    out["r1"] = daily_return.to_numpy()
    out["r20"] = r20.to_numpy()
    out["r60"] = r60.to_numpy()
    out["ma20"] = ma20.to_numpy()
    out["ma60"] = ma60.to_numpy()
    out["ma60_slope20"] = (ma60 / ma60_lag20 - 1.0).to_numpy()
    out["prev_close"] = prev_close.to_numpy()
    out["prior_high20"] = prior_high20.to_numpy()
    out["prior_low20"] = prior_low20.to_numpy()
    out["range_width20"] = (prior_high20 / prior_low20 - 1.0).to_numpy()
    out["flow20"] = flow20.to_numpy()
    out["flow60"] = flow60.to_numpy()
    out["flow20_change10"] = (flow20 - flow20_lag10).to_numpy()
    out["volume_ratio"] = (volume / volume_mean20_prior.replace(0.0, np.nan)).to_numpy()
    out["drawdown20"] = (close / prior_peak20 - 1.0).to_numpy()
    out["close_location"] = close_location.to_numpy()
    out["r60_rank"] = r60_rank.to_numpy()
    out["breadth60"] = df["trade_date"].map(breadth["breadth60"]).to_numpy()
    out["breadth_delta5"] = df["trade_date"].map(breadth["breadth_delta5"]).to_numpy()
    out["median_r1"] = df["trade_date"].map(breadth["median_r1"]).to_numpy()
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    close = pd.to_numeric(out["close"], errors="coerce")
    market_ok = (out["breadth60"] >= 0.48) & (out["breadth_delta5"] > -0.02)
    trend = (close > out["ma20"]) & (out["ma20"] > out["ma60"]) & (out["ma60_slope20"] > 0)
    leader = (out["r60"] > 0.08) & (out["r60_rank"] >= 0.85)
    accumulation = (out["flow20"] > 0.25) & (out["flow60"] > 0.10) & (out["flow20_change10"] > 0.10)
    compact_range = out["range_width20"] <= 0.18
    breakout = (
        (close > out["prior_high20"])
        & (out["prev_close"] <= out["prior_high20"])
        & (out["volume_ratio"] >= 1.50)
        & (out["close_location"] > 0.75)
    )
    buy = (market_ok & trend & leader & accumulation & compact_range & breakout).fillna(False).astype(bool)
    trend_failure = (close < out["ma20"]) & (out["r20"] < 0)
    long_failure = (close < out["ma60"]) | (out["ma60_slope20"] < 0)
    peak_failure = out["drawdown20"] <= -0.16
    sell = (trend_failure | long_failure | peak_failure).fillna(False).astype(bool)
    out["candidate_priority"] = (
        0.38 * out["r60_rank"].fillna(0.0)
        + 0.28 * out["flow20"].fillna(0.0)
        + 0.16 * out["flow60"].fillna(0.0)
        + 0.10 * out["volume_ratio"].clip(0.0, 3.0).fillna(0.0)
        + 0.08 * out["close_location"].fillna(0.0)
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
