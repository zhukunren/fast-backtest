"""Volatility contraction and range expansion continuation hypothesis."""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "goal_2024_3x3_seed04",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "Range compression followed by high-close expansion; an alternative is slower moving-average trend confirmation.",
        "buy_logic": "Select liquid price histories with prior range contraction, current range breakout, and close near the high.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False, observed=True)
    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    volume = df["volume"].astype(float)
    prev_close = grouped["close"].shift(1).astype(float)
    tr = pd.concat([(high - low), (high - prev_close).abs(), (low - prev_close).abs()], axis=1).max(axis=1)
    atr = tr.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(14, min_periods=10).mean())
    atr_pct = atr / close.replace(0, np.nan)
    short_vol = grouped["close"].transform(lambda s: s.pct_change().rolling(5, min_periods=4).std())
    long_vol = grouped["close"].transform(lambda s: s.pct_change().rolling(20, min_periods=15).std())
    prior_high = grouped["high"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).max())
    ma20 = grouped["close"].transform(lambda s: s.rolling(20, min_periods=15).mean())
    ma10 = grouped["close"].transform(lambda s: s.rolling(10, min_periods=8).mean())
    ma60 = grouped["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    vol_ma = grouped["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    out["atr_pct"] = atr_pct
    out["short_vol"] = short_vol
    out["long_vol"] = long_vol
    out["prior_high"] = prior_high
    out["ma20"] = ma20
    out["ma10"] = ma10
    out["ma60"] = ma60
    out["volume_ratio"] = volume / vol_ma.replace(0, np.nan)
    out["close_location"] = (close - low) / (high - low).replace(0, np.nan)
    out["return_20"] = grouped["close"].pct_change(20)
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    contraction = out["short_vol"] < out["long_vol"] * 0.95
    expansion = out["close"] > out["prior_high"]
    trend = (out["close"] > out["ma20"]) & (out["ma20"] > out["ma60"])
    buy = contraction & expansion & trend & (out["close_location"] > 0.82) & out["volume_ratio"].between(1.2, 3.5)
    sell = (out["close"] < out["ma10"] * 0.99) | (out["close"] < out["ma20"] * 0.97)
    out["candidate_priority"] = (
        out["return_20"].fillna(-1) * 0.45
        + out["volume_ratio"].clip(upper=3).fillna(0) * 0.08
        - out["atr_pct"].fillna(1) * 1.5
        + out["close_location"].fillna(0) * 0.1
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
