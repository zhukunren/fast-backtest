"""MA20-zone pullback recovery in a broad, long-term rising market."""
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
    "name": "goal_2024_3x3_seed61_breadth_ma20_pullback_reclaim",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "When market breadth is strong and the 60/120-session trend rises, a two-to-five-session limited pullback into the MA20 zone followed by a close above the prior day's high may provide a low-frequency trend re-entry.",
    "alternative": "A reclaim of the prior three-day high could add confirmation but may enter later and reduce trade count.",
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by_stock = df.groupby("stock_code", sort=False, observed=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    r1 = by_stock["close"].pct_change(1)
    r5 = by_stock["close"].pct_change(5)
    r20 = by_stock["close"].pct_change(20)
    ma20 = by_stock["close"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    ma60 = by_stock["close"].transform(lambda s: s.rolling(60, min_periods=50).mean())
    ma120 = by_stock["close"].transform(lambda s: s.rolling(120, min_periods=100).mean())
    prev_close = by_stock["close"].shift(1)
    prev_high = by_stock["high"].shift(1)
    prior_peak10 = by_stock["high"].transform(lambda s: s.rolling(10, min_periods=8).max().shift(1))
    prior_trough5 = by_stock["low"].transform(lambda s: s.rolling(5, min_periods=4).min().shift(1))
    down_days5 = (r1 < 0).astype(float).groupby(df["stock_code"], sort=False).transform(
        lambda s: s.shift(1).rolling(5, min_periods=5).sum()
    )
    prior_peak20 = by_stock["close"].transform(lambda s: s.rolling(20, min_periods=15).max().shift(1))
    day_range = (high - low).where((high - low) > 0)
    close_location = (close - low) / day_range
    breadth_input = pd.DataFrame(
        {"trade_date": df["trade_date"], "above20": (close > ma20).astype(float), "r1": r1}
    )
    breadth = breadth_input.groupby("trade_date", sort=False).agg(
        breadth20=("above20", "mean"), median_r1=("r1", "median")
    )
    breadth["breadth_delta5"] = breadth["breadth20"] - breadth["breadth20"].shift(5)
    r20_rank = pd.Series(r20, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)
    out["r1"] = r1.to_numpy()
    out["r5"] = r5.to_numpy()
    out["r20"] = r20.to_numpy()
    out["ma20"] = ma20.to_numpy()
    out["ma60"] = ma60.to_numpy()
    out["ma120"] = ma120.to_numpy()
    out["prev_close"] = prev_close.to_numpy()
    out["prev_high"] = prev_high.to_numpy()
    out["down_days5"] = down_days5.to_numpy()
    out["pullback_depth"] = (prior_trough5 / prior_peak10 - 1.0).to_numpy()
    out["prior_trough5"] = prior_trough5.to_numpy()
    out["prior_peak20"] = prior_peak20.to_numpy()
    out["drawdown20"] = (close / prior_peak20 - 1.0).to_numpy()
    out["close_location"] = close_location.to_numpy()
    out["breadth20"] = df["trade_date"].map(breadth["breadth20"]).to_numpy()
    out["breadth_delta5"] = df["trade_date"].map(breadth["breadth_delta5"]).to_numpy()
    out["median_r1"] = df["trade_date"].map(breadth["median_r1"]).to_numpy()
    out["r20_rank"] = r20_rank.to_numpy()
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    close = pd.to_numeric(out["close"], errors="coerce")
    low = pd.to_numeric(out["low"], errors="coerce")
    breadth_ok = (out["breadth20"] >= 0.58) & (out["breadth_delta5"] > 0.0)
    long_trend = (
        (close > out["ma20"])
        & (out["ma20"] > out["ma60"])
        & (out["ma60"] > out["ma120"])
        & (out["r20"] > 0.06)
    )
    pullback = (
        out["down_days5"].between(2, 5)
        & out["pullback_depth"].between(-0.12, -0.02)
        & (out["prior_trough5"] >= out["ma20"] * 0.94)
        & (out["prior_trough5"] <= out["ma20"] * 1.04)
        & (low <= out["ma20"] * 1.04)
        & (close >= out["ma20"] * 0.98)
    )
    prior_high_reclaim = (close > out["prev_high"]) & (out["prev_close"] <= out["prev_high"])
    buy = (
        breadth_ok
        & long_trend
        & pullback
        & prior_high_reclaim
        & (out["r1"] > 0)
        & (out["close_location"] > 0.72)
    ).fillna(False).astype(bool)
    structure_failure = (close < out["ma20"]) & (out["r5"] < 0)
    long_trend_failure = close < out["ma60"]
    peak_failure = out["drawdown20"] <= -0.14
    sell = (structure_failure | long_trend_failure | peak_failure).fillna(False).astype(bool)
    out["candidate_priority"] = (
        0.45 * out["r20_rank"].fillna(0.0)
        + 0.25 * out["breadth20"].fillna(0.0)
        + 0.18 * out["close_location"].fillna(0.0)
        + 0.12 * out["pullback_depth"].clip(-0.15, 0.0).fillna(-0.15)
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
