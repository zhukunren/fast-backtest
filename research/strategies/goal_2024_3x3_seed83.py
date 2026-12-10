"""Breadth washout recovery with oversold entries in long-term leaders."""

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
    "name": "goal_2024_3x3_seed83_breadth_washout_leader_reversal",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "After market participation recovers from a breadth washout, long-term leaders that rank among the most oversold over three sessions may rebound when they reclaim a short local high.",
    "alternative": "A neutral-breadth trend filter without the washout condition may trade more often but lose the contrarian timing advantage.",
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by_stock = df.groupby("stock_code", sort=False, observed=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    r1 = by_stock["close"].pct_change(1)
    r3 = by_stock["close"].pct_change(3)
    r5 = by_stock["close"].pct_change(5)
    r20 = by_stock["close"].pct_change(20)
    r60 = by_stock["close"].pct_change(60)
    r120 = by_stock["close"].pct_change(120)
    ma20 = by_stock["close"].transform(lambda s: s.rolling(20, min_periods=18).mean())
    ma50 = by_stock["close"].transform(lambda s: s.rolling(50, min_periods=45).mean())
    ma60 = by_stock["close"].transform(lambda s: s.rolling(60, min_periods=50).mean())
    ma120 = by_stock["close"].transform(lambda s: s.rolling(120, min_periods=100).mean())
    ma20_lag10 = ma20.groupby(df["stock_code"], sort=False).shift(10)
    prior_high2 = by_stock["high"].transform(lambda s: s.shift(1).rolling(2, min_periods=2).max())
    prior_close = by_stock["close"].shift(1)
    prior_peak20 = by_stock["close"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).max())
    day_range = (high - low).where((high - low) > 0.0)
    close_location = (close - low) / day_range
    breadth_source = pd.DataFrame(
        {
            "trade_date": df["trade_date"],
            "above20": (close > ma20).astype(float),
            "above50": (close > ma50).astype(float),
        }
    )
    breadth = breadth_source.groupby("trade_date", sort=False).agg(
        breadth20=("above20", "mean"), breadth50=("above50", "mean")
    )
    breadth["breadth_delta3"] = breadth["breadth20"] - breadth["breadth20"].shift(3)
    breadth["breadth_delta5"] = breadth["breadth20"] - breadth["breadth20"].shift(5)
    r3_rank = pd.Series(r3, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)
    r60_rank = pd.Series(r60, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)
    r120_rank = pd.Series(r120, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)
    out["r1"] = r1.to_numpy()
    out["r3"] = r3.to_numpy()
    out["r5"] = r5.to_numpy()
    out["r20"] = r20.to_numpy()
    out["r60"] = r60.to_numpy()
    out["r120"] = r120.to_numpy()
    out["ma20"] = ma20.to_numpy()
    out["ma50"] = ma50.to_numpy()
    out["ma60"] = ma60.to_numpy()
    out["ma120"] = ma120.to_numpy()
    out["ma20_slope10"] = (ma20 / ma20_lag10 - 1.0).to_numpy()
    out["prior_high2"] = prior_high2.to_numpy()
    out["prior_close"] = prior_close.to_numpy()
    out["drawdown20"] = (close / prior_peak20 - 1.0).to_numpy()
    out["close_location"] = close_location.to_numpy()
    out["r3_rank"] = r3_rank.to_numpy()
    out["r60_rank"] = r60_rank.to_numpy()
    out["r120_rank"] = r120_rank.to_numpy()
    out["breadth20"] = df["trade_date"].map(breadth["breadth20"]).to_numpy()
    out["breadth50"] = df["trade_date"].map(breadth["breadth50"]).to_numpy()
    out["breadth_delta3"] = df["trade_date"].map(breadth["breadth_delta3"]).to_numpy()
    out["breadth_delta5"] = df["trade_date"].map(breadth["breadth_delta5"]).to_numpy()
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    close = pd.to_numeric(out["close"], errors="coerce")
    # Breadth must be recovering from a weak participation pocket.
    breadth_recovery = (
        (out["breadth20"] <= 0.65)
        & (out["breadth20"] >= 0.30)
        & (out["breadth_delta3"] >= 0.02)
        & (out["breadth_delta5"] >= -0.01)
    )
    long_leader = (
        (close > out["ma120"])
        & (out["ma60"] > out["ma120"])
        & (out["r60"] > 0.08)
        & (out["r120"] > 0.12)
        & (out["r60_rank"] >= 0.65)
        & (out["r120_rank"] >= 0.60)
    )
    short_oversold = (out["r3_rank"] <= 0.20) & (out["r3"] < -0.02) & (close >= out["ma20"] * 0.92)
    reversal = (
        (close > out["prior_high2"])
        & (out["prior_close"] <= out["prior_high2"])
        & (out["r1"] > 0)
        & (out["close_location"] > 0.78)
        & (close >= out["ma20"])
    )
    buy = (breadth_recovery & long_leader & short_oversold & reversal).fillna(False).astype(bool)
    trend_failure = (close < out["ma50"]) | ((close < out["ma20"]) & (out["ma20_slope10"] < 0))
    peak_failure = out["drawdown20"] <= -0.16
    sell = (trend_failure | peak_failure).fillna(False).astype(bool)
    out["candidate_priority"] = (
        0.40 * out["r60_rank"].fillna(0.0)
        + 0.25 * out["r120_rank"].fillna(0.0)
        + 0.20 * (1.0 - out["r3_rank"].fillna(1.0))
        + 0.15 * out["close_location"].fillna(0.0)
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
