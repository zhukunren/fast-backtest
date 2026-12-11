"""Oversold snapback entries within positive medium-term trends."""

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
    "name": "goal_2024_3x3_seed05",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_META["hypothesis"] = (
    "Short oversold pullbacks inside rising medium-term trends tend to snap back over the next few sessions."
)
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "A short-horizon oversold rebound in an established uptrend; a slower alternative is a moving-average pullback entry.",
        "buy_logic": "Buy a bullish close after a low-RSI pullback when close remains above a rising 60-session average.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by = df.groupby("stock_code", sort=False, observed=True)
    close = df["close"].astype(float)
    volume = df["volume"].astype(float)
    delta = by["close"].diff().astype(float)
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(3, min_periods=3).mean())
    avg_loss = loss.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(3, min_periods=3).mean())
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi3 = 100 - 100 / (1 + rs)
    rsi3 = rsi3.mask((avg_loss == 0) & (avg_gain > 0), 100)
    ma10 = by["close"].transform(lambda s: s.rolling(10, min_periods=8).mean())
    ma5 = by["close"].transform(lambda s: s.rolling(5, min_periods=4).mean())
    ma20 = by["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    ma60 = by["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma60_prior = by["close"].transform(lambda s: s.shift(10).rolling(60, min_periods=45).mean())
    prev_rsi = rsi3.groupby(df["stock_code"], sort=False).shift(1)
    ret3 = by["close"].pct_change(3)
    ret20 = by["close"].pct_change(20)
    vol_avg = by["volume"].transform(lambda s: s.rolling(20, min_periods=15).mean())
    out["rsi3"] = rsi3
    out["prev_rsi3"] = prev_rsi
    out["ma10"] = ma10
    out["ma5"] = ma5
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["ma60_prior"] = ma60_prior
    out["ret3"] = ret3
    out["ret20"] = ret20
    out["volume_ratio"] = volume / vol_avg.replace(0, np.nan)
    out["close_vs_ma10"] = close / ma10.replace(0, np.nan)
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    uptrend = (out["close"] > out["ma60"]) & (out["ma60"] > out["ma60_prior"]) & (out["ret20"] > 0.05)
    pullback = (out["prev_rsi3"] < 22) & (out["rsi3"] > out["prev_rsi3"]) & (out["ret3"] < -0.008)
    prior_two_high = (
        out["high"]
        .groupby(out["stock_code"], sort=False)
        .transform(lambda s: s.shift(1).rolling(2, min_periods=2).max())
    )
    bullish_repair = (out["close"] > out["open"]) & (out["close"] > prior_two_high)
    buy = uptrend & pullback & bullish_repair & out["volume_ratio"].between(0.65, 2.3)
    sell = (out["close"] < out["ma5"] * 0.99) | (out["rsi3"] > 78)
    out["candidate_priority"] = (
        out["ret20"].fillna(-1) * 0.55
        + (out["prev_rsi3"].fillna(100).rsub(25)).clip(lower=0, upper=25) * 0.008
        + out["close_vs_ma10"].fillna(0) * 0.08
        - out["volume_ratio"].fillna(1).clip(upper=3) * 0.015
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
