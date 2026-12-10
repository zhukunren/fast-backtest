"""Price and liquidity proxies for durable growth leadership."""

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
    "name": "goal_2024_3x3_seed07",
    "hypothesis": "Persistent price leadership with shallow pullbacks and steady turnover can proxy durable growth demand; no fundamental data is used.",
    "universe_assumption": {"source": "runtime"},
    "expected_market_regimes": ["persistent leadership", "broad risk-on"],
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "Long horizon price persistence and controlled pullback with turnover confirmation.",
        "buy_logic": "Price leadership proxy plus a shallow reset, resumed close strength, and non-extreme volume.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    g = df.groupby("stock_code", sort=False, observed=True)
    c = df["close"].astype(float)
    h = df["high"].astype(float)
    l = df["low"].astype(float)
    v = df["volume"].astype(float)
    r = g["close"].pct_change()
    out["mom_60"] = g["close"].pct_change(60)
    out["mom_120"] = g["close"].pct_change(120)
    out["mom_20"] = g["close"].pct_change(20)
    out["ma20"] = g["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    out["ma60"] = g["close"].transform(lambda s: s.rolling(60, min_periods=48).mean())
    out["ma120"] = g["close"].transform(lambda s: s.rolling(120, min_periods=96).mean())
    out["peak20"] = g["high"].transform(lambda s: s.rolling(20, min_periods=16).max())
    out["vol20"] = r.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(20, min_periods=16).std())
    out["vol60"] = r.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(60, min_periods=48).std())
    out["volume_ratio"] = v / g["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).mean()).replace(
        0, float("nan")
    )
    out["close_location"] = (c - l) / (h - l).replace(0, float("nan"))
    out["day_return"] = r
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    trend = (out["close"] > out["ma60"]) & (out["ma60"] > out["ma120"])
    persistent = (out["mom_120"] > 0.28) & (out["mom_60"] > 0.10)
    pullback = out["close"] / out["peak20"].replace(0, float("nan"))
    resumed = (out["close"] > out["ma20"]) & (
        out["close"] > out["close"].groupby(out["stock_code"], sort=False).shift(1)
    )
    smooth = out["vol20"] < out["vol60"] * 1.25
    buy = (
        trend
        & persistent
        & pullback.between(0.93, 0.995)
        & resumed
        & smooth
        & out["volume_ratio"].between(0.75, 2.2)
        & (out["close_location"] > 0.62)
    )
    sell = (out["close"] < out["ma60"] * 0.975) | (out["day_return"] < -0.085)
    out["candidate_priority"] = (
        out["mom_120"].fillna(-1) * 0.70
        + out["mom_60"].fillna(-1) * 0.25
        + out["mom_20"].fillna(-1) * 0.08
        - out["vol20"].fillna(1) * 3.0
        + (1.0 - pullback).fillna(0) * 0.2
        + out["close_location"].fillna(0) * 0.05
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
