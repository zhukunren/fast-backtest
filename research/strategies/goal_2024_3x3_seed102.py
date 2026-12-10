"""Gap-down reclaim reversal in established daily uptrends."""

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
    "name": "goal_2024_3x3_seed102",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_META["hypothesis"] = (
    "A sharp opening gap down that is fully reclaimed by a strong close can mark a failed selloff when the medium trend is positive."
)
STRATEGY_META["universe_assumption"] = {"source": "runtime"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "Buy failed gap-down selloffs in rising medium-term trends, using the close location to rank reclaim strength.",
        "buy_logic": "Require a material open gap below prior close, close recovery to prior close, and a strong close within the day's range.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    grouped = df.groupby("stock_code", sort=False, observed=True)
    close = df["close"].astype(float)
    open_ = df["open"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    prev_close = grouped["close"].shift(1).astype(float)
    prev_low = grouped["low"].shift(1).astype(float)
    vol = df["volume"].astype(float)
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    out["gap_return"] = open_ / prev_close - 1.0
    out["reclaim"] = close / prev_close - 1.0
    out["close_location"] = (close - low) / (high - low).replace(0, pd.NA)
    out["lower_wick"] = (pd.concat([open_, close], axis=1).min(axis=1) - low) / (high - low).replace(0, pd.NA)
    out["ret5"] = grouped["close"].pct_change(5)
    out["ret20"] = grouped["close"].pct_change(20)
    out["ma10"] = grouped["close"].transform(lambda s: s.rolling(10, min_periods=8).mean())
    out["ma20"] = grouped["close"].transform(lambda s: s.rolling(20, min_periods=15).mean())
    out["ma60"] = grouped["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    out["vol_ratio"] = vol / grouped["volume"].transform(
        lambda s: s.shift(1).rolling(20, min_periods=15).mean()
    ).replace(0, pd.NA)
    gap_event = (
        (out["gap_return"].between(-0.06, -0.025))
        & (close >= prev_close * 0.995)
        & (out["close_location"] >= 0.78)
        & (out["lower_wick"] >= 0.35)
    )
    out["prior_gap_event"] = gap_event.groupby(df["stock_code"], sort=False).shift(1).fillna(False)
    out["prior_high"] = grouped["high"].shift(1)
    out["prior_low"] = prev_low
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    trend = (out["close"] > out["ma60"]) & (out["ma20"] > out["ma60"])
    follow_through = out["prior_gap_event"] & (out["close"] > out["prior_high"])
    buy = (
        trend
        & follow_through
        & (out["ret5"] > 0)
        & (out["ret20"] > 0.05)
        & (out["close_location"] > 0.75)
        & out["vol_ratio"].between(1.05, 2.8)
    )
    sell = (out["close"] < out["ma10"] * 0.98) | (out["close"] < out["ma60"] * 0.95)
    out["candidate_priority"] = (
        out["reclaim"].fillna(-1.0) * 2.0
        + out["lower_wick"].fillna(0.0) * 0.25
        + out["vol_ratio"].clip(upper=3.0).fillna(0.0) * 0.05
        + out["ret20"].fillna(-1.0) * 0.2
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
