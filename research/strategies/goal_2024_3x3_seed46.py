"""Stock-local volatility squeeze followed by first confirmed upside expansion."""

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
    "feature_scope": "stock",
    "name": "goal_2024_3x3_seed46",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "hypothesis": "A stock-local true-range and closing-range squeeze followed by a first upward range expansion with volume confirmation can identify the start of an outsized move.",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "An event-triggered volatility squeeze breakout confirmed by turnover; an alternative is to require a longer moving-average trend stack before expansion.",
        "buy_logic": "After narrow true-range and close-range behavior relative to the stock's own trailing history, buy only the first close beyond the prior range ceiling with higher volume.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by = df.groupby("stock_code", sort=False, observed=True)
    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    volume = df["volume"].astype(float)
    prior_close = by["close"].shift(1).astype(float)
    tr = pd.concat([(high - low), (high - prior_close).abs(), (low - prior_close).abs()], axis=1).max(axis=1)
    atr10 = tr.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(10, min_periods=8).mean())
    atr40 = tr.groupby(df["stock_code"], sort=False).transform(lambda s: s.shift(10).rolling(40, min_periods=30).mean())
    daily_range = (high - low) / close.replace(0, np.nan)
    range10 = daily_range.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(10, min_periods=8).mean())
    range40 = daily_range.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.shift(10).rolling(40, min_periods=30).mean()
    )
    close_ret = by["close"].pct_change()
    vol10 = close_ret.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(10, min_periods=8).std())
    vol40 = close_ret.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.shift(10).rolling(40, min_periods=30).std()
    )
    high20 = by["high"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).max())
    prior_high20 = by["high"].transform(lambda s: s.shift(2).rolling(20, min_periods=16).max())
    low20 = by["low"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).min())
    ma20 = by["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    ma60 = by["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma60_lag = by["close"].transform(lambda s: s.shift(15).rolling(60, min_periods=45).mean())
    volume_base = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).mean())
    out["prior_close"] = prior_close
    out["atr10_pct"] = atr10 / close.replace(0, np.nan)
    out["atr40_pct"] = atr40 / close.replace(0, np.nan)
    out["range10"] = range10
    out["range40"] = range40
    out["vol10"] = vol10
    out["vol40"] = vol40
    out["high20"] = high20
    out["prior_high20"] = prior_high20
    out["low20"] = low20
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["ma60_lag"] = ma60_lag
    out["volume_ratio"] = volume / volume_base.replace(0, np.nan)
    out["close_location"] = (close - low) / (high - low).replace(0, np.nan)
    out["close_range20"] = (prior_close - low20) / (high20 - low20).replace(0, np.nan)
    out["ret20"] = by["close"].pct_change(20)
    out["ret60"] = by["close"].pct_change(60)
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    contraction = (
        (out["atr10_pct"] < out["atr40_pct"] * 0.72)
        & (out["range10"] < out["range40"] * 0.72)
        & (out["vol10"] < out["vol40"] * 0.78)
        & (out["close_range20"] < 0.82)
    )
    # A crossing condition avoids repeated buys while price remains above the same ceiling.
    first_expansion = (out["close"] > out["high20"]) & (out["prior_close"] <= out["prior_high20"])
    event_confirmation = (
        (out["close"] > out["open"])
        & (out["close_location"] > 0.78)
        & (out["volume_ratio"].between(1.25, 4.0))
        & (out["ret20"] > -0.04)
    )
    trend_context = (out["close"] > out["ma20"]) & (out["ma20"] > out["ma60"]) & (out["ma60"] > out["ma60_lag"])
    buy = contraction & first_expansion & event_confirmation & trend_context
    sell = (out["close"] < out["ma20"] * 0.96) | ((out["close"] < out["ma60"]) & (out["ret20"] < -0.04))
    out["candidate_priority"] = (
        out["ret60"].clip(-0.2, 0.8).fillna(-1) * 0.3
        + out["ret20"].clip(-0.2, 0.4).fillna(-1) * 0.2
        + out["volume_ratio"].clip(0, 4).fillna(0) * 0.08
        + out["close_location"].fillna(0) * 0.12
        - out["atr10_pct"].clip(upper=0.15).fillna(0.15) * 0.3
        - out["range10"].clip(upper=0.2).fillna(0.2) * 0.1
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
