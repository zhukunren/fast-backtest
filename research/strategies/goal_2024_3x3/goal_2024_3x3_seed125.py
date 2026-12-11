"""Staircase support trend based on persistent higher daily lows."""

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
    "name": "goal_2024_3x3_seed125",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "hypothesis": "A staircase pattern of repeated higher lows, supported by constructive closes and a rising medium-term trend, may identify resilient leaders with fewer failed breakouts.",
    "universe_assumption": {"source": "runtime"},
    "expected_market_regimes": ["rotating leadership with orderly pullbacks"],
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "Use higher-low structure and close persistence rather than isolated breakouts or overnight gaps.",
        "buy_logic": "Require most of the recent daily lows to rise, constructive closes, and a positive 20/60 session trend.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by = df.groupby("stock_code", sort=False, observed=True)
    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    volume = df["volume"].astype(float)
    ret1 = by["close"].pct_change()
    ret5 = by["close"].pct_change(5)
    ret20 = by["close"].pct_change(20)
    ret60 = by["close"].pct_change(60)
    ma20 = by["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    ma60 = by["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma60_lag = by["close"].transform(lambda s: s.shift(10).rolling(60, min_periods=45).mean())
    low_change = low - by["low"].shift(1)
    higher_low_count5 = (
        (low_change > 0).groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(5, min_periods=5).sum())
    )
    close_change = close - by["close"].shift(1)
    higher_close_count5 = (
        (close_change > 0).groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(5, min_periods=5).sum())
    )
    lower_low_count3 = (
        (low_change < 0).groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(3, min_periods=3).sum())
    )
    vol20 = ret1.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(20, min_periods=16).std())
    vol_mean20 = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).mean())
    volume_ratio = volume / vol_mean20.replace(0, np.nan)
    close_location = (close - low) / (high - low).replace(0, np.nan)
    range_pct = (high - low) / close.replace(0, np.nan)
    range_mean5 = range_pct.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(5, min_periods=4).mean()
    )
    range_mean20 = range_pct.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(20, min_periods=16).mean()
    )
    out["ret5"] = ret5
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["ma60_lag"] = ma60_lag
    out["higher_low_count5"] = higher_low_count5
    out["higher_close_count5"] = higher_close_count5
    out["lower_low_count3"] = lower_low_count3
    out["vol20"] = vol20
    out["volume_ratio"] = volume_ratio
    out["close_location"] = close_location
    out["range_mean5"] = range_mean5
    out["range_mean20"] = range_mean20
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    trend = (out["close"] > out["ma20"]) & (out["ma20"] > out["ma60"]) & (out["ma60"] > out["ma60_lag"])
    staircase = (out["higher_low_count5"] >= 5) & (out["higher_close_count5"] >= 4)
    drift = (out["ret20"] > 0.10) & (out["ret60"] > 0.25) & (out["ret5"] > -0.01)
    calm_participation = out["volume_ratio"].between(0.90, 2.2) & (out["range_mean5"] < out["range_mean20"] * 1.1)
    buy = trend & staircase & drift & calm_participation & (out["close_location"] > 0.62)
    sell = (out["lower_low_count3"] >= 2) | (out["close"] < out["ma20"] * 0.96) | (out["ret20"] < -0.08)
    risk_adjusted_drift = out["ret60"] / (out["vol20"].replace(0, np.nan) * np.sqrt(20.0))
    out["candidate_priority"] = (
        risk_adjusted_drift.fillna(-1.0) * 0.45
        + out["higher_low_count5"].fillna(0) * 0.08
        + out["ret20"].clip(-0.2, 0.3).fillna(-1.0) * 0.25
        + out["close_location"].fillna(0.0) * 0.06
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
