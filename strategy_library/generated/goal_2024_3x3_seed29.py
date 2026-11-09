"""Market breadth conditioned pullback continuation with short-horizon rank priority."""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "goal_2024_3x3_seed29",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "Broad-market breadth gated pullback continuation, ranked by shorter momentum while retaining the v19 eligibility and exit structure; a long-horizon momentum rank is an alternative.",
        "buy_logic": "Require positive breadth, medium-term uptrend, a recent pullback followed by a five-day breakout, strong close location and moderate volume confirmation. Candidate priority gives 20-day momentum the largest weight.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False, observed=True)
    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    volume = df["volume"].astype(float)
    ma5 = grouped["close"].transform(lambda s: s.rolling(5, min_periods=4).mean())
    ma10 = grouped["close"].transform(lambda s: s.rolling(10, min_periods=8).mean())
    ma20 = grouped["close"].transform(lambda s: s.rolling(20, min_periods=15).mean())
    ma60 = grouped["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    prior_high5 = grouped["high"].transform(lambda s: s.shift(1).rolling(5, min_periods=4).max())
    prior_peak15 = grouped["close"].transform(lambda s: s.shift(1).rolling(15, min_periods=10).max())
    volume_ma20 = grouped["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    ret20 = grouped["close"].pct_change(20)
    ret60 = grouped["close"].pct_change(60)

    above20 = (close > ma20).where(ma20.notna())
    breadth = above20.groupby(df["trade_date"], sort=False).transform("mean")
    pullback = (
        ((close / ma20 - 1).between(-0.06, 0.035))
        .groupby(df["stock_code"], sort=False)
        .transform(lambda s: s.shift(1).rolling(8, min_periods=3).max())
    )

    out["ma5"] = ma5
    out["ma10"] = ma10
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["prior_high5"] = prior_high5
    out["prior_peak15"] = prior_peak15
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["breadth"] = breadth
    out["had_pullback"] = pullback
    out["volume_ratio"] = volume / volume_ma20.replace(0, np.nan)
    out["close_location"] = (close - low) / (high - low).replace(0, np.nan)
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    market_ok = out["breadth"] > 0.58
    trend = (out["close"] > out["ma20"]) & (out["ma20"] > out["ma60"]) & (out["close"] > out["ma5"])
    rebound = (out["close"] > out["prior_high5"]) & (out["ret20"] > 0.04)
    quality_confirm = (out["close_location"] > 0.75) & out["volume_ratio"].between(1.0, 3.5)
    buy = market_ok & trend & out["had_pullback"].fillna(False) & rebound & quality_confirm
    peak_drawdown_exit = out["close"] < out["prior_peak15"] * 0.90
    sell = peak_drawdown_exit | (out["close"] < out["ma20"] * 0.97)
    out["candidate_priority"] = (
        out["ret60"].fillna(-1) * 0.50
        + out["ret20"].fillna(-1) * 0.35
        + out["close_location"].fillna(0) * 0.10
        - (out["volume_ratio"].clip(lower=0, upper=5).fillna(1) - 1).abs() * 0.015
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
