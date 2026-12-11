"""Price-channel range expansion with trend and close-quality confirmation."""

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
    "name": "range_expansion_channel_confirmation_3x3",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "A close above a prior multiweek high, with intermediate trends aligned and a strong daily close, may identify expansion moves with follow-through.",
    "universe_assumption": {"source": "runtime"},
    "expected_market_regimes": ["directional market with fresh price discovery"],
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    by = df.groupby("stock_code", sort=False, observed=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    volume = pd.to_numeric(df["volume"], errors="coerce")
    ma20 = by["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    ma60 = by["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    prior_high40 = by["high"].transform(lambda s: s.shift(1).rolling(40, min_periods=32).max())
    prior_low20 = by["low"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).min())
    ret5 = by["close"].pct_change(5)
    ret20 = by["close"].pct_change(20)
    ret60 = by["close"].pct_change(60)
    vol20 = by["close"].transform(lambda s: s.pct_change().rolling(20, min_periods=15).std())
    volume_mean20 = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    day_range = (high - low).replace(0.0, np.nan)
    close_location = (close - low) / day_range
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["prior_high40"] = prior_high40
    out["prior_low20"] = prior_low20
    out["ret5"] = ret5
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["vol20"] = vol20
    out["volume_ratio"] = volume / volume_mean20.replace(0.0, np.nan)
    out["close_location"] = close_location
    out["breakout_strength"] = close / prior_high40 - 1.0
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    buy = (
        (out["close"] > out["prior_high40"] * 1.012)
        & (out["ma20"] > out["ma60"])
        & (out["close"] > out["ma20"])
        & (out["ret20"] > 0.12)
        & (out["ret5"] > 0.015)
        & (out["ret5"] < 0.18)
        & (out["close_location"] > 0.70)
        & out["volume_ratio"].between(0.9, 3.0)
        & (out["vol20"] < 0.10)
    )
    sell = (out["close"] < out["ma20"]) | (out["ret5"] < -0.10) | (out["close"] < out["prior_low20"])
    out["candidate_priority"] = (
        out["ret60"].fillna(-1.0) / out["vol20"].clip(lower=0.01).fillna(0.10)
        + 2.0 * out["breakout_strength"].fillna(-1.0)
        + 0.25 * out["close_location"].fillna(0.0)
    )
    return buy.fillna(False).astype(bool), sell.fillna(False).astype(bool), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _signals)
