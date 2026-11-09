"""Gap-down recovery reversal in strong breadth and durable uptrends."""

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
    "name": "goal_2024_3x3_seed42",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "hypothesis": "When broad market participation is strong, an overnight gap-down that is fully reclaimed into a strong close can mark a shakeout rather than a trend break in medium-term leaders.",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "Strong-breadth gap-down recovery in rising medium-term trends, with trend-based defensive exits; an alternative is a same-day bullish reversal without requiring the close to exceed prior close.",
        "buy_logic": "Require positive 60/120-session trend, broad participation, a material open gap below prior close, and a close above both open and prior close near the day's high.",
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
    ma20 = by["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    ma60 = by["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma120 = by["close"].transform(lambda s: s.rolling(120, min_periods=90).mean())
    ma60_lag = by["close"].transform(lambda s: s.shift(15).rolling(60, min_periods=45).mean())
    ma120_lag = by["close"].transform(lambda s: s.shift(20).rolling(120, min_periods=90).mean())
    ret5 = by["close"].pct_change(5)
    ret20 = by["close"].pct_change(20)
    ret60 = by["close"].pct_change(60)
    volume_mean = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).mean())
    above20 = (close > ma20).where(ma20.notna())
    above60 = (close > ma60).where(ma60.notna())
    breadth20 = above20.groupby(df["trade_date"], sort=False).transform("mean")
    breadth60 = above60.groupby(df["trade_date"], sort=False).transform("mean")
    out["prior_close"] = prior_close
    out["prior_high"] = prior_high
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["ma120"] = ma120
    out["ma60_lag"] = ma60_lag
    out["ma120_lag"] = ma120_lag
    out["ret5"] = ret5
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["gap_return"] = open_ / prior_close.replace(0, np.nan) - 1
    out["close_vs_prior"] = close / prior_close.replace(0, np.nan) - 1
    out["close_location"] = (close - low) / (high - low).replace(0, np.nan)
    out["volume_ratio"] = volume / volume_mean.replace(0, np.nan)
    out["breadth20"] = breadth20
    out["breadth60"] = breadth60
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    breadth = (out["breadth20"] > 0.55) & (out["breadth60"] > 0.48)
    trend = (
        (out["close"] > out["ma60"])
        & (out["ma60"] > out["ma120"])
        & (out["ma60"] > out["ma60_lag"] * 1.02)
        & (out["ma120"] > out["ma120_lag"])
        & (out["ret60"] > 0.08)
    )
    gap_reclaim = (
        (out["gap_return"] <= -0.02)
        & (out["close"] > out["open"])
        & (out["close"] > out["prior_close"])
        & (out["close_location"] > 0.78)
    )
    liquidity_confirmation = out["volume_ratio"].between(0.65, 3.0)
    buy = breadth & trend & gap_reclaim & liquidity_confirmation
    sell = (out["close"] < out["ma60"] * 0.97) | ((out["close"] < out["ma20"] * 0.93) & (out["ret20"] < -0.03))
    out["candidate_priority"] = (
        out["ret60"].clip(-0.2, 0.6).fillna(-1) * 0.35
        + out["ret20"].clip(-0.2, 0.3).fillna(-1) * 0.2
        + out["breadth20"].fillna(0) * 0.15
        + out["breadth60"].fillna(0) * 0.12
        + out["close_location"].fillna(0) * 0.12
        + out["gap_return"].clip(-0.1, 0).fillna(0) * 0.06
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
