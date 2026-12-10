"""Low-amplitude flag continuation with a one-day breakout crossing trigger."""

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
    "name": "goal_2024_3x3_seed20",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "hypothesis": "A quiet, shallow flag within an established rising trend can continue when price crosses above the prior consolidation high; range expansion and volume confirm the move.",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "A trend continuation setup after low-amplitude consolidation, triggered only on the breakout crossing day; a simpler alternative is a moving-average pullback.",
        "buy_logic": "Require aligned rising averages, a compact range near the recent high, and a close crossing above the prior 15-session high, confirmed by range expansion and moderate volume.",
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
    ma10 = by["close"].transform(lambda s: s.rolling(10, min_periods=8).mean())
    ma20 = by["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    ma50 = by["close"].transform(lambda s: s.rolling(50, min_periods=40).mean())
    ma100 = by["close"].transform(lambda s: s.rolling(100, min_periods=80).mean())
    ma50_lag = by["close"].transform(lambda s: s.shift(15).rolling(50, min_periods=40).mean())
    prior_close = by["close"].shift(1).astype(float)
    prior_high = by["high"].shift(1).astype(float)
    prior_low = by["low"].shift(1).astype(float)
    high15 = by["high"].transform(lambda s: s.shift(1).rolling(15, min_periods=12).max())
    prior_high15 = by["high"].transform(lambda s: s.shift(2).rolling(15, min_periods=12).max())
    high60 = by["high"].transform(lambda s: s.shift(1).rolling(60, min_periods=45).max())
    range_pct = (high - low) / close.replace(0, np.nan)
    range10 = range_pct.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(10, min_periods=8).mean())
    range50 = range_pct.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.shift(10).rolling(50, min_periods=38).mean()
    )
    vol10 = ret1.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(10, min_periods=8).std())
    vol50 = ret1.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.shift(10).rolling(50, min_periods=38).std()
    )
    vol_mean = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).mean())
    out["ma10"] = ma10
    out["ma20"] = ma20
    out["ma50"] = ma50
    out["ma100"] = ma100
    out["ma50_lag"] = ma50_lag
    out["prior_close"] = prior_close
    out["prior_high"] = prior_high
    out["prior_low"] = prior_low
    out["high15"] = high15
    out["prior_high15"] = prior_high15
    out["high60"] = high60
    out["range10"] = range10
    out["range50"] = range50
    out["vol10"] = vol10
    out["vol50"] = vol50
    out["volume_ratio"] = volume / vol_mean.replace(0, np.nan)
    out["close_location"] = (close - low) / (high - low).replace(0, np.nan)
    out["ret20"] = by["close"].pct_change(20)
    out["ret60"] = by["close"].pct_change(60)
    out["prior_close_vs_high15"] = prior_close / prior_high15.replace(0, np.nan)
    out["close_vs_high60"] = close / high60.replace(0, np.nan)
    out["prior_day_range"] = (prior_high - prior_low) / prior_close.replace(0, np.nan)
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    trend = (out["close"] > out["ma20"]) & (out["ma20"] > out["ma50"]) & (out["ma50"] > out["ma100"])
    slope = out["ma50"] > out["ma50_lag"] * 1.04
    base = (
        (out["range10"] < out["range50"] * 0.70)
        & (out["vol10"] < out["vol50"] * 0.75)
        & (out["close_vs_high60"] > 0.93)
        & (out["ret20"] > 0.01)
    )
    crossing = (out["close"] > out["high15"]) & (out["prior_close"] <= out["prior_high15"])
    confirmation = (
        (out["close"] > out["open"])
        & (out["close_location"] > 0.82)
        & (out["prior_day_range"] < out["range50"] * 1.25)
        & (out["close"] > out["prior_close"] * 1.015)
        & out["volume_ratio"].between(1.2, 3.0)
    )
    buy = trend & slope & base & crossing & confirmation
    sell = (out["close"] < out["ma10"]) | ((out["close"] < out["ma20"]) & (out["ret20"] < -0.02))
    out["candidate_priority"] = (
        out["ret60"].fillna(-1) * 0.42
        + out["ret20"].fillna(-1) * 0.26
        + (out["close"] / out["ma20"].replace(0, np.nan) - 1).clip(-0.2, 0.3).fillna(-1) * 0.2
        + out["close_location"].fillna(0) * 0.08
        - out["vol10"].clip(upper=0.15).fillna(0.15) * 0.35
        - out["volume_ratio"].clip(lower=0, upper=4).fillna(1) * 0.01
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
