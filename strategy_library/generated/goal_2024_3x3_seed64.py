"""Multi-horizon momentum leaders with trend-slope and peak-drawdown exits."""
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
    "feature_scope": "cross_section",
    "name": "goal_2024_3x3_seed64_multihorizon_momentum_leaders",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "Stocks with positive 21/63/126-session momentum, high cross-sectional ranks, and rising moving-average structure tend to remain leaders; trend-slope failure and a material drawdown from a prior high provide exits.",
    "alternative": "A single dominant intermediate horizon may improve responsiveness but risks ranking temporary surges too highly.",
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by_stock = df.groupby("stock_code", sort=False, observed=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    r21 = by_stock["close"].pct_change(21)
    r63 = by_stock["close"].pct_change(63)
    r126 = by_stock["close"].pct_change(126)
    ma20 = by_stock["close"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    ma60 = by_stock["close"].transform(lambda s: s.rolling(60, min_periods=50).mean())
    ma120 = by_stock["close"].transform(lambda s: s.rolling(120, min_periods=100).mean())
    ma20_past10 = ma20.groupby(df["stock_code"], sort=False).shift(10)
    ma60_past20 = ma60.groupby(df["stock_code"], sort=False).shift(20)
    prior_peak60 = by_stock["close"].transform(lambda s: s.rolling(60, min_periods=45).max().shift(1))
    r21_rank = pd.Series(r21, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)
    r63_rank = pd.Series(r63, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)
    r126_rank = pd.Series(r126, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)
    out["r21"] = r21.to_numpy()
    out["r63"] = r63.to_numpy()
    out["r126"] = r126.to_numpy()
    out["r21_rank"] = r21_rank.to_numpy()
    out["r63_rank"] = r63_rank.to_numpy()
    out["r126_rank"] = r126_rank.to_numpy()
    out["ma20"] = ma20.to_numpy()
    out["ma60"] = ma60.to_numpy()
    out["ma120"] = ma120.to_numpy()
    out["ma20_slope10"] = (ma20 / ma20_past10 - 1.0).to_numpy()
    out["ma60_slope20"] = (ma60 / ma60_past20 - 1.0).to_numpy()
    out["drawdown60"] = (close / prior_peak60 - 1.0).to_numpy()
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    close = pd.to_numeric(out["close"], errors="coerce")
    absolute_momentum = (out["r21"] > 0.05) & (out["r63"] > 0.12) & (out["r126"] > 0.20)
    relative_leadership = (
        (out["r21_rank"] >= 0.78)
        & (out["r63_rank"] >= 0.78)
        & (out["r126_rank"] >= 0.75)
    )
    absolute_trend = (
        (close > out["ma20"])
        & (out["ma20"] > out["ma60"])
        & (out["ma60"] > out["ma120"])
        & (out["ma20_slope10"] > 0)
        & (out["ma60_slope20"] > 0)
    )
    buy = (absolute_momentum & relative_leadership & absolute_trend).fillna(False).astype(bool)
    slope_failure = (out["ma20"] < out["ma60"]) & (out["ma20_slope10"] < 0)
    trend_break = close < out["ma60"]
    peak_drawdown = out["drawdown60"] <= -0.18
    sell = (slope_failure | trend_break | peak_drawdown).fillna(False).astype(bool)
    out["candidate_priority"] = (
        0.24 * out["r21_rank"].fillna(0.0)
        + 0.34 * out["r63_rank"].fillna(0.0)
        + 0.32 * out["r126_rank"].fillna(0.0)
        + 0.10 * out["ma60_slope20"].clip(-0.2, 0.2).fillna(0.0)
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
