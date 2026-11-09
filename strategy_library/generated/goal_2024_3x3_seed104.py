"""Close-location volume accumulation with medium and long trend persistence."""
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
    "name": "goal_2024_3x3_seed104_close_location_accumulation",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "Repeated closes in the upper part of daily ranges, weighted by trading volume, can reveal persistent accumulation in established rising trends before the trend becomes extended.",
    "alternative": "A shorter ten-day money-flow window could react earlier but may amplify single-session noise.",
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
    r120 = by_stock["close"].pct_change(120)
    ma20 = by_stock["close"].transform(lambda s: s.rolling(20, min_periods=18).mean())
    ma50 = by_stock["close"].transform(lambda s: s.rolling(50, min_periods=45).mean())
    ma60 = by_stock["close"].transform(lambda s: s.rolling(60, min_periods=50).mean())
    ma120 = by_stock["close"].transform(lambda s: s.rolling(120, min_periods=100).mean())
    ma50_lag20 = ma50.groupby(df["stock_code"], sort=False).shift(20)
    ma120_lag20 = ma120.groupby(df["stock_code"], sort=False).shift(20)
    daily_range = (high - low).where((high - low) > 0.0)
    money_flow_multiplier = ((2.0 * close - high - low) / daily_range).clip(-1.0, 1.0)
    money_flow_volume = money_flow_multiplier.fillna(0.0) * volume
    volume_sum20 = volume.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(20, min_periods=16).sum()
    )
    volume_sum60 = volume.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(60, min_periods=45).sum()
    )
    flow_volume20 = money_flow_volume.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(20, min_periods=16).sum()
    )
    flow_volume60 = money_flow_volume.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(60, min_periods=45).sum()
    )
    cmf20 = flow_volume20 / volume_sum20.replace(0.0, np.nan)
    cmf60 = flow_volume60 / volume_sum60.replace(0.0, np.nan)
    cmf20_lag10 = cmf20.groupby(df["stock_code"], sort=False).shift(10)
    prior_peak60 = by_stock["close"].transform(lambda s: s.shift(1).rolling(60, min_periods=45).max())
    r60_rank = pd.Series(r60, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)
    cmf60_rank = pd.Series(cmf60, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)
    breadth_input = pd.DataFrame(
        {"trade_date": df["trade_date"], "above50": (close > ma50).astype(float), "r1": daily_return}
    )
    breadth = breadth_input.groupby("trade_date", sort=False).agg(
        breadth50=("above50", "mean"), median_r1=("r1", "median")
    )
    breadth["breadth_delta5"] = breadth["breadth50"] - breadth["breadth50"].shift(5)
    out["r20"] = r20.to_numpy()
    out["r60"] = r60.to_numpy()
    out["r120"] = r120.to_numpy()
    out["ma20"] = ma20.to_numpy()
    out["ma50"] = ma50.to_numpy()
    out["ma60"] = ma60.to_numpy()
    out["ma120"] = ma120.to_numpy()
    out["ma50_slope20"] = (ma50 / ma50_lag20 - 1.0).to_numpy()
    out["ma120_slope20"] = (ma120 / ma120_lag20 - 1.0).to_numpy()
    out["cmf20"] = cmf20.to_numpy()
    out["cmf60"] = cmf60.to_numpy()
    out["cmf20_change10"] = (cmf20 - cmf20_lag10).to_numpy()
    out["r60_rank"] = r60_rank.to_numpy()
    out["cmf60_rank"] = cmf60_rank.to_numpy()
    out["drawdown60"] = (close / prior_peak60 - 1.0).to_numpy()
    out["breadth50"] = df["trade_date"].map(breadth["breadth50"]).to_numpy()
    out["breadth_delta5"] = df["trade_date"].map(breadth["breadth_delta5"]).to_numpy()
    out["median_r1"] = df["trade_date"].map(breadth["median_r1"]).to_numpy()
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    close = pd.to_numeric(out["close"], errors="coerce")
    market_ok = (out["breadth50"] >= 0.48) & (out["breadth_delta5"] > -0.02)
    long_trend = (
        (close > out["ma20"])
        & (out["ma20"] > out["ma50"])
        & (out["ma50"] > out["ma120"])
        & (out["ma50_slope20"] > 0)
        & (out["ma120_slope20"] > -0.005)
    )
    accumulation = (
        (out["cmf20"] > 0.10)
        & (out["cmf60"] > 0.04)
        & (out["cmf20_change10"] > 0.03)
        & (out["cmf60_rank"] >= 0.70)
    )
    leadership = (out["r20"] > 0.02) & (out["r60"] > 0.08) & (out["r60_rank"] >= 0.70)
    buy = (market_ok & long_trend & accumulation & leadership).fillna(False).astype(bool)
    flow_failure = (out["cmf20"] < -0.08) & (out["cmf20_change10"] < 0)
    trend_failure = (close < out["ma20"]) & (out["r20"] < 0)
    long_failure = close < out["ma60"]
    peak_failure = out["drawdown60"] <= -0.18
    sell = (flow_failure | trend_failure | long_failure | peak_failure).fillna(False).astype(bool)
    out["candidate_priority"] = (
        0.34 * out["r60_rank"].fillna(0.0)
        + 0.30 * out["cmf60_rank"].fillna(0.0)
        + 0.22 * out["cmf20"].clip(-1.0, 1.0).fillna(0.0)
        + 0.14 * out["ma50_slope20"].clip(-0.2, 0.2).fillna(0.0)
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
