"""Priority-layered A/B sleeves: oversold reclaims plus one daily right-tail breakout."""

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
    "name": "goal_2024_3x3_seed53",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "hypothesis": "Allocate at most one daily slot candidate to the strongest high-relative-strength breakout, while prioritizing the remaining 3x3 TopN opportunities for short-term oversold reclaims in an improving broad-market uptrend.",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "A short-term reclaim sleeve receives most TopN priority, while a cross-sectionally ranked single breakout candidate per day retains right-tail potential; a slower alternative is to rank all candidates by 20-day return.",
        "buy_logic": "A sleeve buys first MA5 recovery after a recent two-to-five-session oversold episode under improving breadth. B sleeve buys only the top-ranked 20-session breakout in strong breadth and long trend.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by = df.groupby("stock_code", sort=False, observed=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    volume = pd.to_numeric(df["volume"], errors="coerce")
    prior_close = by["close"].shift(1).astype(float)
    ma5 = by["close"].transform(lambda s: s.rolling(5, min_periods=4).mean())
    ma10 = by["close"].transform(lambda s: s.rolling(10, min_periods=8).mean())
    ma20 = by["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    ma50 = by["close"].transform(lambda s: s.rolling(50, min_periods=40).mean())
    ma60 = by["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma120 = by["close"].transform(lambda s: s.rolling(120, min_periods=90).mean())
    prior_ma5 = ma5.groupby(df["stock_code"], sort=False).shift(1)
    ma60_lag = by["close"].transform(lambda s: s.shift(15).rolling(60, min_periods=45).mean())
    ma120_lag = by["close"].transform(lambda s: s.shift(20).rolling(120, min_periods=90).mean())
    high20 = by["high"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).max())
    prior_high20 = by["high"].transform(lambda s: s.shift(2).rolling(20, min_periods=16).max())
    peak10_prior = by["close"].transform(lambda s: s.shift(1).rolling(10, min_periods=7).max())
    trough5 = by["close"].transform(lambda s: s.rolling(5, min_periods=4).min())
    ret1 = by["close"].pct_change()
    ret2 = by["close"].pct_change(2)
    ret5 = by["close"].pct_change(5)
    ret20 = by["close"].pct_change(20)
    ret60 = by["close"].pct_change(60)
    prior_ret2 = ret2.groupby(df["stock_code"], sort=False).shift(1)
    vol_mean20 = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    above20 = (close > ma20).where(ma20.notna())
    date_breadth = above20.groupby(df["trade_date"], sort=False).mean().sort_index()
    date_breadth_delta5 = date_breadth - date_breadth.shift(5)
    breadth = df["trade_date"].map(date_breadth)
    breadth_delta5 = df["trade_date"].map(date_breadth_delta5)
    ret20_rank = ret20.groupby(df["trade_date"], sort=False).rank(pct=True, method="average")
    ret60_rank = ret60.groupby(df["trade_date"], sort=False).rank(pct=True, method="average")
    out["prior_close"] = prior_close
    out["ma5"] = ma5
    out["ma10"] = ma10
    out["ma20"] = ma20
    out["ma50"] = ma50
    out["ma60"] = ma60
    out["ma120"] = ma120
    out["prior_ma5"] = prior_ma5
    out["ma60_lag"] = ma60_lag
    out["ma120_lag"] = ma120_lag
    out["high20"] = high20
    out["prior_high20"] = prior_high20
    out["peak10_prior"] = peak10_prior
    out["trough5"] = trough5
    out["ret2"] = ret2
    out["prior_ret2"] = prior_ret2
    out["ret5"] = ret5
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["ret20_rank"] = ret20_rank
    out["ret60_rank"] = ret60_rank
    out["volume_ratio"] = volume / vol_mean20.replace(0, np.nan)
    out["breadth"] = breadth
    out["breadth_delta5"] = breadth_delta5
    out["pullback5_from_peak10"] = trough5 / peak10_prior.replace(0, np.nan) - 1
    out["close_location"] = (close - low) / (high - low).replace(0, np.nan)
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    improving_breadth = (out["breadth"] >= 0.54) & (out["breadth_delta5"] >= 0)
    medium_trend = (
        (out["close"] > out["ma50"])
        & (out["ma20"] > out["ma50"])
        & (out["ma60"] > out["ma120"])
        & (out["ma60"] > out["ma60_lag"])
        & (out["ret20"] > 0.02)
    )

    reclaim_family = (
        improving_breadth
        & medium_trend
        & ((out["prior_ret2"] <= -0.025) | (out["pullback5_from_peak10"] <= -0.06))
        & (out["close"] > out["ma5"])
        & (out["prior_close"] <= out["prior_ma5"])
        & (out["ret2"] > 0.005)
        & (out["ret5"] > -0.015)
        & (out["close_location"] > 0.65)
    )

    raw_breakout = (
        (out["breadth"] > 0.581)
        & (out["close"] > out["ma20"])
        & (out["ma20"] > out["ma60"])
        & (out["ma60"] > out["ma120"])
        & (out["ma60"] > out["ma60_lag"])
        & (out["ret60"] > 0.30)
        & (out["ret60_rank"] > 0.90)
        & (out["close"] > out["high20"])
        & (out["prior_close"] <= out["prior_high20"])
        & (out["close_location"] > 0.78)
        & out["volume_ratio"].between(1.1, 3.5)
    )
    # A stock-date belongs to one sleeve only. Rank eligible B signals causally within
    # each complete date panel and keep exactly the strongest one as a right-tail slot candidate.
    b_strength = 0.55 * out["ret60_rank"] + 0.30 * out["ret20_rank"] + 0.15 * out["close_location"]
    eligible_b_strength = b_strength.where(raw_breakout & ~reclaim_family)
    b_daily_rank = eligible_b_strength.groupby(out["trade_date"], sort=False).rank(method="first", ascending=False)
    breakout_family = raw_breakout & ~reclaim_family & (b_daily_rank <= 1)
    buy = reclaim_family | breakout_family

    failed_reclaim = (out["close"] < out["ma10"]) & (out["ret2"] < -0.01) & (out["ret20"] < 0.08)
    broken_trend = (out["close"] < out["ma20"]) & (out["ret5"] < 0)
    sell = failed_reclaim | broken_trend | (out["close"] < out["ma50"])

    # Priority bands reserve the top-ranked B signal above the A sleeve while keeping
    # all other B candidates out; A candidates then occupy the remaining TopN slots.
    reclaim_priority = (
        2.15
        + out["ret20_rank"].fillna(0) * 0.30
        + out["breadth"].fillna(0) * 0.22
        + out["ret2"].clip(-0.08, 0.08).fillna(0) * 0.50
    )
    breakout_priority = 3.05 + b_strength.fillna(0) * 0.25
    out["candidate_priority"] = np.where(reclaim_family, reclaim_priority, breakout_priority)
    out["signal_family"] = np.where(reclaim_family, 1.0, np.where(breakout_family, 2.0, 0.0))
    return buy.fillna(False), sell.fillna(False), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _signals)
