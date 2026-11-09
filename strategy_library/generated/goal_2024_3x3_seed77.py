"""Relative-strength leaders reclaim short-term highs after pullbacks as breadth improves."""
from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "goal_2024_3x3_seed77",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "Ranks established 2–3 month leaders, waits for a five-day pullback and short-term high reclaim, and gates new entries on improving breadth and stable volume; gap-triggered entry is an alternative.",
        "buy_logic": "Require positive medium-term trend, high same-day cross-sectional 60-day strength, a prior five-day decline, current reclaim above the preceding short-term high, rising market breadth, and stable prior volume behavior.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False, observed=True)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    close = df["close"].astype(float)
    open_price = df["open"].astype(float)
    volume = df["volume"].astype(float)

    ma5 = grouped["close"].transform(lambda s: s.rolling(5, min_periods=4).mean())
    ma20 = grouped["close"].transform(lambda s: s.rolling(20, min_periods=15).mean())
    ma60 = grouped["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma60_lag10 = grouped["close"].transform(lambda s: s.shift(10).rolling(60, min_periods=45).mean())
    prior_high5 = grouped["high"].transform(lambda s: s.shift(1).rolling(5, min_periods=4).max())
    prior_peak15 = grouped["close"].transform(lambda s: s.shift(1).rolling(15, min_periods=10).max())
    ret1 = grouped["close"].pct_change()
    ret5 = grouped["close"].pct_change(5)
    prior_ret5 = grouped["close"].transform(lambda s: s.pct_change(5).shift(1))
    ret20 = grouped["close"].pct_change(20)
    ret60 = grouped["close"].pct_change(60)

    above20 = (close > ma20).where(ma20.notna())
    breadth = above20.groupby(df["trade_date"], sort=False).transform("mean")
    breadth_by_date = pd.to_numeric(
        breadth.groupby(df["trade_date"], sort=False).first(), errors="coerce"
    ).sort_index()
    breadth_slope5 = df["trade_date"].map(breadth_by_date - breadth_by_date.shift(5))
    ret60_rank = ret60.groupby(df["trade_date"], sort=False).rank(pct=True, method="average")

    volume_ma20_prior = grouped["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    volume_ratio = volume / volume_ma20_prior.replace(0, np.nan)
    prior_volume_std5 = volume_ratio.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.shift(1).rolling(5, min_periods=4).std()
    )
    prior_volume_mean5 = volume_ratio.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.shift(1).rolling(5, min_periods=4).mean()
    )

    out["ma5"] = ma5
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["ma60_lag10"] = ma60_lag10
    out["prior_high5"] = prior_high5
    out["prior_peak15"] = prior_peak15
    out["ret1"] = ret1
    out["ret5"] = ret5
    out["prior_ret5"] = prior_ret5
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["ret60_rank"] = ret60_rank
    out["breadth"] = breadth
    out["breadth_slope5"] = breadth_slope5
    out["volume_ratio"] = volume_ratio
    out["prior_volume_std5"] = prior_volume_std5
    out["prior_volume_mean5"] = prior_volume_mean5
    out["close_location"] = (close - low) / (high - low).replace(0, np.nan)
    out["intraday_return"] = close / open_price.replace(0, np.nan) - 1.0
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    market_ok = (out["breadth"] > 0.50) & (out["breadth_slope5"] > 0.0)
    leader = (
        (out["close"] > out["ma60"])
        & (out["ma60"] > out["ma60_lag10"])
        & (out["ma20"] > out["ma60"])
        & (out["ret60_rank"] > 0.75)
    )
    pullback = (out["prior_ret5"] < -0.02) & (out["prior_ret5"] > -0.14)
    volume_stability = (out["prior_volume_mean5"] < 1.20) & (out["prior_volume_std5"] < 0.55)
    reclaim = (
        (out["close"] > out["prior_high5"])
        & (out["close"] > out["ma5"])
        & (out["close"] > out["open"])
        & (out["intraday_return"] > 0.005)
        & (out["close_location"] > 0.72)
    )
    buy = market_ok & leader & pullback & volume_stability & reclaim
    peak_exit = out["close"] < out["prior_peak15"] * 0.90
    trend_failure_exit = out["close"] < out["ma20"] * 0.95
    sell = peak_exit | trend_failure_exit
    out["candidate_priority"] = (
        out["ret60"].fillna(-1) * 0.55
        + out["ret20"].fillna(-1) * 0.20
        + out["intraday_return"].clip(lower=-0.1, upper=0.1).fillna(0) * 0.15
        + out["close_location"].fillna(0) * 0.10
    )
    return buy.fillna(False), sell.fillna(False), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        from strategies.api import compute_feature_batch
        return compute_feature_batch(panel, _features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        from strategies.api import compute_signal_batch
        return compute_signal_batch(panel, _signals)
