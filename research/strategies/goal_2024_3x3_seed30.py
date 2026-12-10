"""Market breadth gated pullback reversal within durable uptrends."""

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
    "name": "goal_2024_3x3_seed30",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "hypothesis": "In broad risk-on market conditions, acute pullbacks to the 20-session average in rising 60/120-session trends can mean-revert and resume upward.",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "Market breadth gated pullback continuation with first-strengthening entry and trend/stop exits; a slower alternative is a simple 20-session moving-average rebound.",
        "buy_logic": "Require strong breadth, positive 60/120-session trend alignment, an acute short pullback near the 20-session average, then a bullish close above the prior high.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by = df.groupby("stock_code", sort=False, observed=True)
    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    volume = df["volume"].astype(float)
    ma5 = by["close"].transform(lambda s: s.rolling(5, min_periods=4).mean())
    ma20 = by["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    ma60 = by["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma120 = by["close"].transform(lambda s: s.rolling(120, min_periods=90).mean())
    ma60_lag = by["close"].transform(lambda s: s.shift(15).rolling(60, min_periods=45).mean())
    ma120_lag = by["close"].transform(lambda s: s.shift(20).rolling(120, min_periods=90).mean())
    prior_close = by["close"].shift(1).astype(float)
    prior_high = by["high"].shift(1).astype(float)
    prior_low = by["low"].shift(1).astype(float)
    prior_high5 = by["high"].transform(lambda s: s.shift(1).rolling(5, min_periods=4).max())
    low5 = by["low"].transform(lambda s: s.rolling(5, min_periods=4).min())
    low10_prior = by["low"].transform(lambda s: s.shift(1).rolling(10, min_periods=8).min())
    ret3 = by["close"].pct_change(3)
    ret5 = by["close"].pct_change(5)
    ret20 = by["close"].pct_change(20)
    vol_avg = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).mean())
    day_range = (high - low) / close.replace(0, np.nan)
    avg_range20 = day_range.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(20, min_periods=16).mean()
    )
    above20 = (close / ma20.replace(0, np.nan) > 1).where(ma20.notna())
    above60 = (close / ma60.replace(0, np.nan) > 1).where(ma60.notna())
    breadth20 = above20.groupby(df["trade_date"], sort=False).transform("mean")
    breadth60 = above60.groupby(df["trade_date"], sort=False).transform("mean")
    out["ma5"] = ma5
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["ma120"] = ma120
    out["ma60_lag"] = ma60_lag
    out["ma120_lag"] = ma120_lag
    out["prior_close"] = prior_close
    out["prior_high"] = prior_high
    out["prior_low"] = prior_low
    out["prior_high5"] = prior_high5
    out["low5"] = low5
    out["low10_prior"] = low10_prior
    out["ret3"] = ret3
    out["ret5"] = ret5
    out["ret20"] = ret20
    out["volume_ratio"] = volume / vol_avg.replace(0, np.nan)
    out["day_range"] = day_range
    out["avg_range20"] = avg_range20
    out["breadth20"] = breadth20
    out["breadth60"] = breadth60
    out["close_location"] = (close - low) / (high - low).replace(0, np.nan)
    out["ma20_gap"] = close / ma20.replace(0, np.nan) - 1
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    breadth_ok = (out["breadth20"] > 0.45) & (out["breadth60"] > 0.40)
    trend = (
        (out["close"] > out["ma60"])
        & (out["ma60"] > out["ma120"])
        & (out["ma60"] > out["ma60_lag"] * 1.025)
        & (out["ma120"] > out["ma120_lag"] * 1.01)
    )
    pullback = (
        (out["ret3"] < -0.025)
        & (out["ret5"] < -0.035)
        & out["ma20_gap"].between(-0.065, 0.035)
        & (out["low5"] < out["ma20"] * 1.025)
        & (out["close"] > out["ma20"] * 0.92)
    )
    first_strength = (out["close"] > out["open"]) & (out["close"] > out["prior_high"]) & (out["close_location"] > 0.68)
    volume_confirm = out["volume_ratio"].between(0.7, 2.8)
    buy = breadth_ok & trend & pullback & first_strength & volume_confirm
    # Exit on a failed pullback stop or a confirmed break of the medium trend.
    sell = (out["close"] < out["ma20"] * 0.94) | ((out["close"] < out["ma60"]) & (out["ret20"] < -0.06))
    out["candidate_priority"] = (
        out["breadth20"].fillna(0) * 0.18
        + out["breadth60"].fillna(0) * 0.15
        + out["ret20"].clip(-0.2, 0.4).fillna(-1) * 0.25
        + out["ma60"].div(out["ma120"].replace(0, np.nan)).sub(1).clip(-0.2, 0.4).fillna(-1) * 0.2
        + out["close_location"].fillna(0) * 0.12
        - out["avg_range20"].clip(upper=0.1).fillna(0.1) * 0.25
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
