"""Quiet-base expansion and controlled gap continuation rule."""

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
    "name": "goal_2024_3x3_seed111",
    "hypothesis": "A stock emerging from a quiet multiweek base with orderly turnover and a modest opening gap may attract persistent demand.",
    "universe_assumption": {"source": "runtime"},
    "expected_market_regimes": ["trend resumption", "selective risk-on"],
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "Compression breakout with limited gap extension.",
        "buy_logic": "Require a low-volatility base, close above the prior range, and a small positive opening gap; a pure close breakout is an alternative.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    g = df.groupby("stock_code", sort=False, observed=True)
    c, o, h, l, v = (df[k].astype(float) for k in ("close", "open", "high", "low", "volume"))
    prev_c = g["close"].shift(1).astype(float)
    ret = g["close"].pct_change()
    tr = pd.concat([(h - l), (h - prev_c).abs(), (l - prev_c).abs()], axis=1).max(axis=1)
    out["atr_pct"] = tr.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(14, min_periods=11).mean()
    ) / c.replace(0, float("nan"))
    out["rv10"] = ret.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(10, min_periods=8).std())
    out["rv40"] = ret.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(40, min_periods=32).std())
    out["prior_high20"] = g["high"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).max())
    out["prior_high10"] = g["high"].transform(lambda s: s.shift(1).rolling(10, min_periods=8).max())
    out["ma20"] = g["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    out["ma60"] = g["close"].transform(lambda s: s.rolling(60, min_periods=48).mean())
    out["ma120"] = g["close"].transform(lambda s: s.rolling(120, min_periods=96).mean())
    out["volume_ratio"] = v / g["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).mean()).replace(
        0, float("nan")
    )
    out["gap"] = o / prev_c.replace(0, float("nan")) - 1
    out["close_location"] = (c - l) / (h - l).replace(0, float("nan"))
    out["mom20"] = g["close"].pct_change(20)
    out["mom60"] = g["close"].pct_change(60)
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    compressed = out["rv10"] < out["rv40"] * 0.78
    trend = (out["close"] > out["ma60"]) & (out["ma60"] > out["ma120"])
    breakout = (out["close"] > out["prior_high10"]) & (out["close"] > out["prior_high20"] * 0.985)
    buy = (
        compressed
        & trend
        & breakout
        & (out["mom20"] > 0.0)
        & (out["mom60"] > 0.12)
        & out["gap"].between(0.0, 0.012)
        & out["volume_ratio"].between(0.95, 2.0)
        & (out["close_location"] > 0.86)
    )
    sell = (out["close"] < out["ma20"] * 0.98) | (out["close"] < out["ma60"] * 0.91)
    out["candidate_priority"] = (
        out["mom60"].fillna(-1) * 0.62
        + out["mom20"].fillna(-1) * 0.24
        + out["volume_ratio"].clip(upper=2).fillna(0) * 0.05
        + out["close_location"].fillna(0) * 0.18
        - out["atr_pct"].fillna(1) * 1.35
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
