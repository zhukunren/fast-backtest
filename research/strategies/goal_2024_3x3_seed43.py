"""Two-family TopN strategy: trend pullback rebound plus sparse right-tail breakouts."""

from __future__ import annotations

import numpy as np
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
    "name": "goal_2024_3x3_seed43",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "hypothesis": "Use trend pullback rebounds in strong breadth for more frequent wins and reserve a minority of selection opportunities for rare high-relative-strength 20-session breakouts that can contribute large winners.",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "An A/B signal blend uses high-priority trend pullback rebounds for the majority of picks and a lower-frequency relative-strength breakout family for right-tail participation; a single-family alternative is pullback-only.",
        "buy_logic": "A family buys a high-breadth trend support rebound; B family buys a one-time 20-session high breakout in top relative-strength trends. Both share a deterministic price-based exit.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by = df.groupby("stock_code", sort=False, observed=True)
    close = df["close"].astype(float)
    open_ = df["open"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    volume = df["volume"].astype(float)
    prior_close = by["close"].shift(1).astype(float)
    prior_high = by["high"].shift(1).astype(float)
    ma5 = by["close"].transform(lambda s: s.rolling(5, min_periods=4).mean())
    ma20 = by["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    ma60 = by["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma120 = by["close"].transform(lambda s: s.rolling(120, min_periods=90).mean())
    ma60_lag = by["close"].transform(lambda s: s.shift(15).rolling(60, min_periods=45).mean())
    ma120_lag = by["close"].transform(lambda s: s.shift(20).rolling(120, min_periods=90).mean())
    high20 = by["high"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).max())
    prior_high20 = by["high"].transform(lambda s: s.shift(2).rolling(20, min_periods=16).max())
    low5 = by["low"].transform(lambda s: s.rolling(5, min_periods=4).min())
    ret1 = by["close"].pct_change()
    ret3 = by["close"].pct_change(3)
    ret5 = by["close"].pct_change(5)
    ret20 = by["close"].pct_change(20)
    ret60 = by["close"].pct_change(60)
    vol20 = ret1.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(20, min_periods=16).std())
    volume_mean = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).mean())
    above20 = (close > ma20).where(ma20.notna())
    above60 = (close > ma60).where(ma60.notna())
    breadth20 = above20.groupby(df["trade_date"], sort=False).transform("mean")
    breadth60 = above60.groupby(df["trade_date"], sort=False).transform("mean")
    rs_rank = ret60.groupby(df["trade_date"], sort=False).rank(pct=True, method="average")
    out["prior_close"] = prior_close
    out["prior_high"] = prior_high
    out["ma5"] = ma5
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["ma120"] = ma120
    out["ma60_lag"] = ma60_lag
    out["ma120_lag"] = ma120_lag
    out["high20"] = high20
    out["prior_high20"] = prior_high20
    out["low5"] = low5
    out["ret3"] = ret3
    out["ret5"] = ret5
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["vol20"] = vol20
    out["volume_ratio"] = volume / volume_mean.replace(0, np.nan)
    out["breadth20"] = breadth20
    out["breadth60"] = breadth60
    out["rs_rank"] = rs_rank
    out["close_location"] = (close - low) / (high - low).replace(0, np.nan)
    out["close_vs_ma20"] = close / ma20.replace(0, np.nan) - 1
    out["open_return"] = close / open_.replace(0, np.nan) - 1
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    broad_risk_on = (out["breadth20"] > 0.55) & (out["breadth60"] > 0.47)
    long_trend = (
        (out["close"] > out["ma60"])
        & (out["ma60"] > out["ma120"])
        & (out["ma60"] > out["ma60_lag"] * 1.02)
        & (out["ma120"] > out["ma120_lag"])
    )

    # Family A: a three-to-five-session drift into rising support followed by a strong reclaim.
    a_setup = (
        broad_risk_on
        & long_trend
        & (out["ret3"] < -0.018)
        & (out["ret5"] < -0.01)
        & (out["low5"] < out["ma20"] * 1.012)
        & out["close_vs_ma20"].between(-0.035, 0.035)
        & (out["close"] > out["open"])
        & (out["close"] > out["prior_high"])
        & (out["close_location"] > 0.78)
        & out["volume_ratio"].between(0.7, 2.5)
    )

    # Family B: a sparse one-day crossing above the prior 20-session ceiling.
    b_setup = (
        broad_risk_on
        & long_trend
        & (out["close"] > out["high20"])
        & (out["prior_close"] <= out["prior_high20"])
        & (out["ret60"] > 0.30)
        & (out["rs_rank"] > 0.90)
        & (out["close_location"] > 0.84)
        & out["volume_ratio"].between(1.25, 3.2)
    )
    buy = a_setup | b_setup
    sell = (out["close"] < out["ma20"] * 0.97) | (out["close"] < out["ma60"])

    # Typical A candidates rank above B; exceptional B strength can still compete
    # for an unfilled TopN slot without bypassing the shared framework selection.
    a_priority = (
        2.4
        + out["breadth20"].fillna(0) * 0.25
        + out["close_location"].fillna(0) * 0.2
        + out["ret20"].clip(-0.2, 0.3).fillna(-1) * 0.2
        - out["vol20"].clip(upper=0.15).fillna(0.15) * 0.3
    )
    b_priority = (
        1.75
        + out["rs_rank"].fillna(0) * 0.55
        + out["ret60"].clip(-0.2, 0.8).fillna(-1) * 0.25
        + out["volume_ratio"].clip(upper=3.5).fillna(0) * 0.02
    )
    out["candidate_priority"] = np.where(a_setup, a_priority, b_priority)
    out["signal_family"] = np.where(a_setup, 1.0, np.where(b_setup, 2.0, 0.0))
    return buy.fillna(False), sell.fillna(False), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _signals)
