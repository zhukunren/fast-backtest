"""Capitulation exhaustion and rebound within a medium-term uptrend."""

from __future__ import annotations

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
    "name": "goal_2024_3x3_seed108",
    "hypothesis": "A sharp short-term selloff in a still-positive medium-term price structure followed by a strong recovery candle may indicate exhausted selling pressure.",
    "universe_assumption": {"source": "runtime"},
    "expected_market_regimes": ["selective rebound", "uptrend with corrections"],
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "Short-horizon washout recovery conditioned on a positive 120-session trend.",
        "buy_logic": "Enter after a multi-session drop and a strong close reversal while price remains above its long moving average; a breakout continuation rule is a suitable alternative.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    g = df.groupby("stock_code", sort=False, observed=True)
    c = df["close"].astype(float)
    o = df["open"].astype(float)
    h = df["high"].astype(float)
    l = df["low"].astype(float)
    v = df["volume"].astype(float)
    out["ret1"] = g["close"].pct_change()
    out["ret3"] = g["close"].pct_change(3)
    out["ret5"] = g["close"].pct_change(5)
    out["ma10"] = g["close"].transform(lambda s: s.rolling(10, min_periods=8).mean())
    out["ma20"] = g["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    out["ma60"] = g["close"].transform(lambda s: s.rolling(60, min_periods=48).mean())
    out["ma120"] = g["close"].transform(lambda s: s.rolling(120, min_periods=96).mean())
    out["peak20_prior"] = g["high"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).max())
    out["prior_high3"] = g["high"].transform(lambda s: s.shift(1).rolling(3, min_periods=3).max())
    out["volume_ratio"] = v / g["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).mean()).replace(
        0, float("nan")
    )
    out["close_location"] = (c - l) / (h - l).replace(0, float("nan"))
    out["body_return"] = c / o.replace(0, float("nan")) - 1.0
    out["turnover_stability"] = g["volume"].transform(lambda s: s.rolling(20, min_periods=16).std()) / g[
        "volume"
    ].transform(lambda s: s.rolling(20, min_periods=16).mean()).replace(0, float("nan"))
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    trend = (out["close"] > out["ma120"]) & (out["ma60"] > out["ma120"])
    washout = out["ret5"].between(-0.16, -0.045)
    prior_close = out["close"].groupby(out["stock_code"], sort=False).shift(1)
    reversal = (
        (out["ret1"] > 0.025)
        & (out["close"] > out["prior_high3"])
        & (out["close"] > prior_close * 1.01)
        & (out["body_return"] > 0.018)
        & (out["close_location"] > 0.78)
    )
    buy = (
        trend
        & (out["close"] > out["ma20"])
        & (out["close"] > out["ma10"])
        & washout
        & reversal
        & out["volume_ratio"].between(0.8, 2.4)
    )
    sell = out["close"] < out["ma20"] * 0.97
    distance_from_peak = out["close"] / out["peak20_prior"].replace(0, float("nan"))
    out["candidate_priority"] = (
        out["ret1"].fillna(0) * 1.5
        + out["close_location"].fillna(0) * 0.32
        + distance_from_peak.fillna(0) * 0.1
        + out["volume_ratio"].clip(upper=2.5).fillna(0) * 0.04
        - out["turnover_stability"].fillna(2) * 0.025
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
