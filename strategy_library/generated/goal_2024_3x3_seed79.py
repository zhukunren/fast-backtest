"""Mean-reversion reclaim after a recent overextension within a strong trend."""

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
    "name": "goal_2024_3x3_seed79",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "hypothesis": "In broad risk-on conditions, a sharp extension inside a rising medium trend can mean-revert to a short-average support band; fading volume followed by first MA5 reclaim may offer a higher-hit continuation entry while retaining longer trend exposure.",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "A broad-market trend pullback strategy waits for a recent overextension, volume decay into a short moving-average band and a first MA5 reclaim; price-based MA20/MA60 and wide peak exits preserve longer trends.",
        "buy_logic": "Require rising medium-term averages and strong breadth, a prior 5-session surge or close extension above MA20, then a low-volume pullback into the MA5/MA10 band and a bullish first close back above MA5.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by = df.groupby("stock_code", sort=False, observed=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    open_ = pd.to_numeric(df["open"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    volume = pd.to_numeric(df["volume"], errors="coerce")
    prior_close = by["close"].shift(1).astype(float)
    ma5 = by["close"].transform(lambda s: s.rolling(5, min_periods=4).mean())
    ma10 = by["close"].transform(lambda s: s.rolling(10, min_periods=8).mean())
    ma20 = by["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    ma60 = by["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma120 = by["close"].transform(lambda s: s.rolling(120, min_periods=90).mean())
    prior_ma5 = ma5.groupby(df["stock_code"], sort=False).shift(1)
    ma60_lag = by["close"].transform(lambda s: s.shift(15).rolling(60, min_periods=45).mean())
    peak60_prior = by["close"].transform(lambda s: s.shift(1).rolling(60, min_periods=45).max())
    prior_high = by["high"].shift(1).astype(float)
    prior_low = by["low"].shift(1).astype(float)
    ret1 = by["close"].pct_change()
    ret3 = by["close"].pct_change(3)
    ret5 = by["close"].pct_change(5)
    ret20 = by["close"].pct_change(20)
    ret60 = by["close"].pct_change(60)
    prior_volume_mean = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    prior_volume_max5 = by["volume"].transform(lambda s: s.shift(1).rolling(5, min_periods=4).max())
    prior_range10_low = by["low"].transform(lambda s: s.shift(1).rolling(10, min_periods=8).min())
    extension = ((close / ma20.replace(0, np.nan) - 1) > 0.12) | (ret5 > 0.14)
    recent_extension = (
        extension.groupby(df["stock_code"], sort=False).transform(lambda s: s.shift(1).rolling(10, min_periods=1).max())
        > 0
    )
    above20 = (close > ma20).where(ma20.notna())
    breadth_by_date = above20.groupby(df["trade_date"], sort=False).mean().sort_index()
    breadth20 = df["trade_date"].map(breadth_by_date)
    candle_range = (high - low).replace(0, np.nan)
    volume_ratio = volume / prior_volume_mean.replace(0, np.nan)
    out["prior_close"] = prior_close
    out["prior_high"] = prior_high
    out["prior_low"] = prior_low
    out["ma5"] = ma5
    out["ma10"] = ma10
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["ma120"] = ma120
    out["prior_ma5"] = prior_ma5
    out["ma60_lag"] = ma60_lag
    out["peak60_prior"] = peak60_prior
    out["ret3"] = ret3
    out["ret5"] = ret5
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["volume_ratio"] = volume_ratio
    out["prior_volume_max5"] = prior_volume_max5
    out["recent_extension"] = recent_extension.astype(float)
    out["prior_range10_low"] = prior_range10_low
    out["breadth20"] = breadth20
    out["close_location"] = (close - low) / candle_range
    out["body_return"] = close / open_.replace(0, np.nan) - 1
    out["ma5_gap"] = close / ma5.replace(0, np.nan) - 1
    out["ma10_gap"] = close / ma10.replace(0, np.nan) - 1
    out["ma20_gap"] = close / ma20.replace(0, np.nan) - 1
    out["volume_decay_vs_recent_max"] = volume / prior_volume_max5.replace(0, np.nan)
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    broad = out["breadth20"] > 0.55
    medium_trend = (
        (out["close"] > out["ma60"])
        & (out["ma60"] > out["ma120"])
        & (out["ma60"] > out["ma60_lag"] * 1.02)
        & (out["ret60"] > 0.10)
        & (out["ret20"] > 0.02)
    )
    pullback_band = (
        (out["recent_extension"] > 0)
        & (out["low"] <= out["ma10"] * 1.02)
        & (out["low"] >= out["ma20"] * 0.94)
        & out["ma5_gap"].between(-0.04, 0.035)
        & (out["ma10_gap"] < 0.05)
        & (out["ret3"] < 0.04)
    )
    volume_fade = (out["volume_decay_vs_recent_max"] < 0.70) & (out["volume_ratio"] < 1.05)
    first_reclaim = (
        (out["close"] > out["ma5"])
        & (out["prior_close"] <= out["prior_ma5"])
        & (out["close"] > out["open"])
        & (out["close"] > out["prior_high"])
        & (out["close_location"] > 0.68)
    )
    buy = broad & medium_trend & pullback_band & volume_fade & first_reclaim
    early_failure = (out["close"] < out["ma20"] * 0.97) & (out["ret5"] < 0)
    medium_failure = out["close"] < out["ma60"]
    long_trend_stop = out["close"] < out["peak60_prior"] * 0.84
    sell = early_failure | medium_failure | long_trend_stop
    out["candidate_priority"] = (
        out["ret60"].clip(-0.2, 0.6).fillna(-1) * 0.28
        + out["ret20"].clip(-0.2, 0.4).fillna(-1) * 0.20
        + out["breadth20"].fillna(0) * 0.14
        + out["close_location"].fillna(0) * 0.16
        + (1 - out["volume_decay_vs_recent_max"].clip(0, 1)).fillna(0) * 0.12
        + out["ma5_gap"].clip(-0.1, 0.1).fillna(0) * 0.10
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
