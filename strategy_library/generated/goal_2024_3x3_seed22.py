"""Improving breadth and persistent relative strength with peak-pullback protection."""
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
    "name": "goal_2024_3x3_seed22_breadth_persistent_rs_peak_guard",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "Improving market participation combined with persistent cross-sectional leadership selects durable trends; an 18-session peak drawdown and trend failure protect open gains and limit losses.",
    "alternative": "A fixed breakout entry can replace the trend resumption entry but may admit more short-lived spikes.",
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by_stock = df.groupby("stock_code", sort=False, observed=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    r5 = by_stock["close"].pct_change(5)
    r20 = by_stock["close"].pct_change(20)
    r60 = by_stock["close"].pct_change(60)
    ma20 = by_stock["close"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    ma50 = by_stock["close"].transform(lambda s: s.rolling(50, min_periods=50).mean())
    prior_peak18 = by_stock["close"].transform(lambda s: s.rolling(18, min_periods=12).max().shift(1))
    # Breadth uses all names in the supplied eligible panel and same-day information only.
    breadth_src = pd.DataFrame(
        {"trade_date": df["trade_date"], "above20": (close > ma20).astype(float), "return5": r5}
    )
    breadth = breadth_src.groupby("trade_date", sort=False).agg(
        breadth20=("above20", "mean"), median_return5=("return5", "median")
    )
    breadth["breadth_delta5"] = breadth["breadth20"] - breadth["breadth20"].shift(5)
    rank20 = pd.Series(r20, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)
    rank60 = pd.Series(r60, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)
    rank20_persist = rank20.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(5, min_periods=4).mean()
    )
    out["r5"] = r5.to_numpy()
    out["r20"] = r20.to_numpy()
    out["r60"] = r60.to_numpy()
    out["ma20"] = ma20.to_numpy()
    out["ma50"] = ma50.to_numpy()
    out["prior_peak18"] = prior_peak18.to_numpy()
    out["peak_drawdown18"] = (close / prior_peak18 - 1.0).to_numpy()
    out["breadth20"] = df["trade_date"].map(breadth["breadth20"]).to_numpy()
    out["breadth_delta5"] = df["trade_date"].map(breadth["breadth_delta5"]).to_numpy()
    out["median_return5"] = df["trade_date"].map(breadth["median_return5"]).to_numpy()
    out["rank20"] = rank20.to_numpy()
    out["rank60"] = rank60.to_numpy()
    out["rank20_persist"] = rank20_persist.to_numpy()
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    close = pd.to_numeric(out["close"], errors="coerce")
    breadth_improving = (out["breadth20"] >= 0.54) & (out["breadth_delta5"] > 0.01)
    trend = (close > out["ma20"]) & (out["ma20"] > out["ma50"])
    leadership = (
        (out["r20"] > 0.04)
        & (out["r60"] > 0.12)
        & (out["rank20"] >= 0.82)
        & (out["rank60"] >= 0.78)
        & (out["rank20_persist"] >= 0.78)
    )
    resumption = (out["r5"] > 0.0) & (close <= out["ma20"] * 1.12)
    buy = (breadth_improving & trend & leadership & resumption).fillna(False).astype(bool)
    peak_guard = out["peak_drawdown18"] <= -0.095
    trend_failure = (close < out["ma20"]) & (out["r20"] < 0)
    deeper_failure = (close < out["ma50"]) | (out["r20"] < -0.08)
    sell = (peak_guard | trend_failure | deeper_failure).fillna(False).astype(bool)
    out["candidate_priority"] = (
        0.32 * out["rank20"].fillna(0.0)
        + 0.30 * out["rank20_persist"].fillna(0.0)
        + 0.22 * out["rank60"].fillna(0.0)
        + 0.10 * out["breadth20"].fillna(0.0)
        + 0.06 * out["median_return5"].clip(-0.1, 0.1).fillna(0.0)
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
