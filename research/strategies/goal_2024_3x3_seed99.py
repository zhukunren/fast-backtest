"""Quiet base and turnover expansion breakout rules."""

from __future__ import annotations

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
    "name": "goal_2024_3x3_seed99",
    "hypothesis": "A multi-week advance that pauses with compressed range and turnover may resume when price expands above its recent base.",
    "universe_assumption": {"source": "runtime"},
    "expected_market_regimes": ["persistent leadership", "rotating bull market"],
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "Price range compression and turnover contraction inside an established advance, followed by a confirmed base breakout.",
        "buy_logic": "Buy above a prior 15-session high when the recent base was quiet and turnover expands with a strong close.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    grouped = df.groupby("stock_code", sort=False, observed=True)
    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    volume = df["volume"].astype(float)
    out = df.loc[:, ["trade_date", "stock_code"]].copy()

    out["close"] = close
    out["high"] = high
    out["low"] = low
    out["ret10"] = grouped["close"].pct_change(10)
    out["ret40"] = grouped["close"].pct_change(40)
    out["ma20"] = grouped["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    out["ma10"] = grouped["close"].transform(lambda s: s.rolling(10, min_periods=8).mean())
    out["ma50"] = grouped["close"].transform(lambda s: s.rolling(50, min_periods=38).mean())
    out["base_high"] = grouped["high"].transform(lambda s: s.shift(1).rolling(15, min_periods=12).max())
    out["base_low"] = grouped["low"].transform(lambda s: s.shift(1).rolling(10, min_periods=8).min())
    out["base_high_5"] = grouped["high"].transform(lambda s: s.shift(4).rolling(10, min_periods=8).max())
    volume5 = grouped["volume"].transform(lambda s: s.shift(1).rolling(5, min_periods=4).mean())
    volume20 = grouped["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    out["volume_ratio"] = volume / volume20.replace(0, float("nan"))
    out["quiet_ratio"] = volume5 / volume20.replace(0, float("nan"))
    out["close_location"] = (close - low) / (high - low).replace(0, float("nan"))
    out["base_width"] = (out["base_high_5"] - out["base_low"]) / close.replace(0, float("nan"))
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    established_advance = (out["ret40"] > 0.25) & (out["ret10"] > 0.02) & (out["close"] > out["ma50"])
    quiet_base = (out["quiet_ratio"] < 0.7) & (out["base_width"] < 0.18)
    breakout = (out["close"] > out["base_high"]) & (out["close_location"] > 0.76)
    volume_confirmation = out["volume_ratio"].between(1.5, 3.8)
    buy = established_advance & quiet_base & breakout & volume_confirmation & (out["ma20"] > out["ma50"])
    sell = (out["close"] < out["ma10"] * 0.985) | (out["ret10"] < -0.12)
    out["candidate_priority"] = (
        out["ret40"].fillna(-1) * 0.48
        + out["ret10"].fillna(-1) * 0.35
        + out["close_location"].fillna(0) * 0.12
        + (out["volume_ratio"].clip(upper=3.0).fillna(0) - 1.0) * 0.08
        - out["base_width"].fillna(1.0) * 0.2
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
