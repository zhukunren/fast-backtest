"""Cross-sectional risk-normalized momentum after a quiet trend flag."""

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
    "name": "goal_2024_3x3_seed16",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "hypothesis": "Among stocks in rising long trends, quiet consolidations followed by renewed strength favor persistent relative winners after adjusting momentum for realized risk.",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "Cross-sectional risk-normalized momentum with a low-amplitude trend flag and a renewed-strength trigger; a simpler alternative is raw 60-session momentum.",
        "buy_logic": "Select a rising 120-session trend with strong risk-adjusted 60-session momentum, a quiet recent flag near highs, and a bullish range expansion.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by = df.groupby("stock_code", sort=False, observed=True)
    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    volume = df["volume"].astype(float)
    ret1 = by["close"].pct_change()
    ret20 = by["close"].pct_change(20)
    ret60 = by["close"].pct_change(60)
    vol20 = ret1.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(20, min_periods=16).std())
    vol60 = ret1.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(60, min_periods=45).std())
    ma20 = by["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    ma60 = by["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma120 = by["close"].transform(lambda s: s.rolling(120, min_periods=90).mean())
    ma60_lag = by["close"].transform(lambda s: s.shift(20).rolling(60, min_periods=45).mean())
    high20_prior = by["high"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).max())
    high10_prior = by["high"].transform(lambda s: s.shift(1).rolling(10, min_periods=8).max())
    range_pct = (high - low) / close.replace(0, np.nan)
    range_avg = range_pct.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(10, min_periods=8).mean())
    range_baseline = range_pct.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.shift(10).rolling(40, min_periods=30).mean()
    )
    vol_avg = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).mean())
    risk_adj = ret60 / (vol60 * np.sqrt(60)).replace(0, np.nan)
    # Complete-date ranks use the entire eligible panel; no cross-date information is used.
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["vol20"] = vol20
    out["vol60"] = vol60
    out["risk_adj_mom"] = risk_adj
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["ma120"] = ma120
    out["ma60_lag"] = ma60_lag
    out["high20_prior"] = high20_prior
    out["high10_prior"] = high10_prior
    out["range_avg"] = range_avg
    out["range_baseline"] = range_baseline
    out["volume_ratio"] = volume / vol_avg.replace(0, np.nan)
    out["close_location"] = (close - low) / (high - low).replace(0, np.nan)
    out["rs_rank"] = risk_adj.groupby(df["trade_date"], sort=False).rank(pct=True, method="average")
    out["mom_rank"] = ret60.groupby(df["trade_date"], sort=False).rank(pct=True, method="average")
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    long_trend = (out["close"] > out["ma120"]) & (out["ma60"] > out["ma120"]) & (out["ma60"] > out["ma60_lag"])
    strong_momentum = (out["ret60"] > 0.12) & (out["rs_rank"] > 0.78) & (out["mom_rank"] > 0.72)
    quiet_flag = (
        (out["range_avg"] < out["range_baseline"] * 0.78)
        & (out["close"] > out["ma20"] * 0.97)
        & (out["close"] > out["high20_prior"] * 0.91)
    )
    restart = (out["close"] > out["high10_prior"]) & (out["close"] > out["open"]) & (out["close_location"] > 0.68)
    buy = long_trend & strong_momentum & quiet_flag & restart & out["volume_ratio"].between(0.8, 3.2)
    sell = (out["close"] < out["ma20"] * 0.97) | ((out["close"] < out["ma60"]) & (out["ret20"] < -0.04))
    out["candidate_priority"] = (
        out["rs_rank"].fillna(0) * 0.55
        + out["mom_rank"].fillna(0) * 0.2
        + out["risk_adj_mom"].clip(-1, 2).fillna(-1) * 0.15
        + out["ret20"].clip(-0.2, 0.3).fillna(-1) * 0.1
        - out["vol20"].clip(upper=0.15).fillna(0.15) * 0.3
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
