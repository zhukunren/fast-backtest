"""High-long-trend leaders bought on an extreme three-day pullback recovery."""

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
    "name": "goal_2024_3x3_seed60_long_trend_leader_pullback",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "Among stocks above rising 60/120-session averages and near the top of 20-session relative strength, an extreme three-session cross-sectional pullback that intraday recovers its prior close while holding MA20 may be a high-probability re-entry with long-trend right-tail potential.",
    "alternative": "A less extreme pullback percentile could capture more setups but may admit ordinary noise rather than capitulation.",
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
    ma20 = by_stock["close"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    ma10 = by_stock["close"].transform(lambda s: s.rolling(10, min_periods=10).mean())
    ma60 = by_stock["close"].transform(lambda s: s.rolling(60, min_periods=50).mean())
    ma120 = by_stock["close"].transform(lambda s: s.rolling(120, min_periods=100).mean())
    prev_close = by_stock["close"].shift(1)
    prior_peak20 = by_stock["close"].transform(lambda s: s.rolling(20, min_periods=15).max().shift(1))
    day_range = (high - low).where((high - low) > 0)
    close_location = (close - low) / day_range
    r3_rank = pd.Series(r3, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)
    r20_rank = pd.Series(r20, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)
    out["r1"] = r1.to_numpy()
    out["r3"] = r3.to_numpy()
    out["r5"] = r5.to_numpy()
    out["r20"] = r20.to_numpy()
    out["ma20"] = ma20.to_numpy()
    out["ma10"] = ma10.to_numpy()
    out["ma60"] = ma60.to_numpy()
    out["ma120"] = ma120.to_numpy()
    out["prev_close"] = prev_close.to_numpy()
    out["prior_peak20"] = prior_peak20.to_numpy()
    out["drawdown20"] = (close / prior_peak20 - 1.0).to_numpy()
    out["close_location"] = close_location.to_numpy()
    out["r3_rank"] = r3_rank.to_numpy()
    out["r20_rank"] = r20_rank.to_numpy()
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    close = pd.to_numeric(out["close"], errors="coerce")
    low = pd.to_numeric(out["low"], errors="coerce")
    long_trend = (close > out["ma20"]) & (out["ma60"] > out["ma120"]) & (out["ma20"] > out["ma60"])
    relative_leader = (out["r20"] > 0.05) & (out["r20_rank"] >= 0.90)
    oversold = out["r3_rank"] <= 0.10
    intraday_recovery = (low <= out["prev_close"]) & (close > out["prev_close"]) & (out["r1"] > 0)
    buy = (
        (
            long_trend
            & relative_leader
            & oversold
            & (close >= out["ma20"])
            & (close > out["ma10"])
            & intraday_recovery
            & (out["close_location"] > 0.85)
        )
        .fillna(False)
        .astype(bool)
    )
    peak_exit = out["drawdown20"] <= -0.14
    medium_trend_exit = (close < out["ma20"]) & (out["r5"] < 0)
    long_trend_exit = (close < out["ma60"]) & (out["r20"] < 0)
    sell = (peak_exit | medium_trend_exit | long_trend_exit).fillna(False).astype(bool)
    out["candidate_priority"] = (
        0.52 * out["r20_rank"].fillna(0.0)
        + 0.28 * (1.0 - out["r3_rank"].fillna(1.0))
        + 0.20 * out["close_location"].fillna(0.0)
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
