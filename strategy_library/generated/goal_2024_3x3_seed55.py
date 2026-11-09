"""Fast pullback reversal in a broad, persistent uptrend."""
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
    "name": "goal_2024_3x3_seed55_fast_pullback_reversal",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "Short two-to-five-session selloffs inside a long uptrend can mean-revert when price closes back over MA5 with positive short returns and a strong daily close; dual-speed exits cut failed bounces while preserving long trends.",
    "alternative": "Waiting for a higher moving-average reclaim may improve confirmation but lose the first rebound leg.",
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by_stock = df.groupby("stock_code", sort=False, observed=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    r1 = by_stock["close"].pct_change(1)
    r2 = by_stock["close"].pct_change(2)
    r5 = by_stock["close"].pct_change(5)
    r20 = by_stock["close"].pct_change(20)
    ma5 = by_stock["close"].transform(lambda s: s.rolling(5, min_periods=5).mean())
    ma10 = by_stock["close"].transform(lambda s: s.rolling(10, min_periods=10).mean())
    ma20 = by_stock["close"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    ma50 = by_stock["close"].transform(lambda s: s.rolling(50, min_periods=50).mean())
    prior_peak10 = by_stock["high"].transform(lambda s: s.rolling(10, min_periods=8).max().shift(1))
    prior_trough5 = by_stock["low"].transform(lambda s: s.rolling(5, min_periods=4).min().shift(1))
    down_days5 = (r1 < 0).astype(float).groupby(df["stock_code"], sort=False).transform(
        lambda s: s.shift(1).rolling(5, min_periods=5).sum()
    )
    prior_close = by_stock["close"].shift(1)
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
    r1_rank = pd.Series(r1, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)
    out["r1"] = r1.to_numpy()
    out["r2"] = r2.to_numpy()
    out["r5"] = r5.to_numpy()
    out["r20"] = r20.to_numpy()
    out["ma5"] = ma5.to_numpy()
    out["ma10"] = ma10.to_numpy()
    out["ma20"] = ma20.to_numpy()
    out["ma50"] = ma50.to_numpy()
    out["prior_peak10"] = prior_peak10.to_numpy()
    out["prior_trough5"] = prior_trough5.to_numpy()
    out["prior_pullback"] = (prior_trough5 / prior_peak10 - 1.0).to_numpy()
    out["down_days5"] = down_days5.to_numpy()
    out["prior_close"] = prior_close.to_numpy()
    out["close_location"] = close_location.to_numpy()
    out["breadth20"] = df["trade_date"].map(breadth["breadth20"]).to_numpy()
    out["breadth_delta5"] = df["trade_date"].map(breadth["breadth_delta5"]).to_numpy()
    out["median_r1"] = df["trade_date"].map(breadth["median_r1"]).to_numpy()
    out["r20_rank"] = r20_rank.to_numpy()
    out["r1_rank"] = r1_rank.to_numpy()
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    close = pd.to_numeric(out["close"], errors="coerce")
    breadth_ok = (out["breadth20"] >= 0.52) & (out["breadth_delta5"] >= 0.0)
    long_trend = (close > out["ma50"]) & (out["ma20"] > out["ma50"]) & (out["r20"] > 0.04)
    sharp_pullback = (
        out["down_days5"].between(2, 5)
        & out["prior_pullback"].between(-0.14, -0.035)
        & (out["prior_trough5"] >= out["ma20"] * 0.88)
    )
    short_reclaim = (close > out["ma5"]) & (out["r1"] > 0) & (out["r2"] > 0)
    avoid_chase = (close <= out["ma5"] * 1.05) & (close <= out["ma20"] * 1.16)
    buy = (
        breadth_ok
        & long_trend
        & sharp_pullback
        & short_reclaim
        & avoid_chase
        & (out["close_location"] > 0.74)
    ).fillna(False).astype(bool)
    short_failure = (close < out["ma5"]) & (out["r2"] < -0.015)
    long_failure = ((close < out["ma20"]) & (out["r5"] < 0)) | (close < out["ma50"])
    sell = (short_failure | long_failure).fillna(False).astype(bool)
    out["candidate_priority"] = (
        0.36 * out["r20_rank"].fillna(0.0)
        + 0.30 * out["r1_rank"].fillna(0.0)
        + 0.20 * out["breadth20"].fillna(0.0)
        + 0.14 * out["close_location"].fillna(0.0)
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
