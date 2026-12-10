"""Moderate gap-up continuation confirmed by intraday price strength."""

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
    "name": "gap_up_intraday_continuation_3x3",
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
    "hypothesis": "A moderate overnight gap that holds its strength through the close, within a positive intermediate trend, may signal continuation rather than an exhausted opening spike.",
    "universe_assumption": {"source": "runtime"},
    "expected_market_regimes": ["positive breadth with moderate momentum continuation"],
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    by = df.groupby("stock_code", sort=False, observed=True)
    open_ = pd.to_numeric(df["open"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    close = pd.to_numeric(df["close"], errors="coerce")
    volume = pd.to_numeric(df["volume"], errors="coerce")
    prior_close = by["close"].shift(1).astype(float)
    prior_high = by["high"].shift(1).astype(float)
    ma10 = by["close"].transform(lambda s: s.rolling(10, min_periods=8).mean())
    ma20 = by["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    ma30 = by["close"].transform(lambda s: s.rolling(30, min_periods=24).mean())
    ma60 = by["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma60_lag = by["close"].transform(lambda s: s.shift(15).rolling(60, min_periods=45).mean())
    ret3 = by["close"].pct_change(3)
    ret5 = by["close"].pct_change(5)
    ret20 = by["close"].pct_change(20)
    ret60 = by["close"].pct_change(60)
    vol20 = by["close"].transform(lambda s: s.pct_change().rolling(20, min_periods=15).std())
    vol_mean20 = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    day_range = (high - low).replace(0.0, np.nan)
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    out["prior_close"] = prior_close
    out["prior_high"] = prior_high
    out["ma10"] = ma10
    out["ma20"] = ma20
    out["ma30"] = ma30
    out["ma60"] = ma60
    out["ma60_lag"] = ma60_lag
    out["ret3"] = ret3
    out["ret5"] = ret5
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["vol20"] = vol20
    out["gap"] = open_ / prior_close.replace(0.0, np.nan) - 1.0
    out["intraday_return"] = close / open_.replace(0.0, np.nan) - 1.0
    out["close_location"] = (close - low) / day_range
    out["volume_ratio"] = volume / vol_mean20.replace(0.0, np.nan)
    out["prior_gap"] = out["gap"].groupby(df["stock_code"], sort=False).shift(1)
    out["prior_close_location"] = out["close_location"].groupby(df["stock_code"], sort=False).shift(1)
    out["prior_close"] = prior_close
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    buy = (
        (out["ma20"] > out["ma60"])
        & (out["close"] > out["ma20"])
        & (out["ma60"] > out["ma60_lag"])
        & (out["ret60"] > 0.15)
        & (out["ret20"] > 0.15)
        & out["gap"].between(0.02, 0.06)
        & (out["intraday_return"] > 0.015)
        & (out["intraday_return"] < 0.08)
        & (out["close_location"] > 0.80)
        & out["volume_ratio"].between(1.0, 2.5)
        & (out["vol20"] < 0.07)
    )
    sell = (out["close"] < out["ma30"]) | (out["ret5"] < -0.12) | (out["ret3"] < -0.12)
    out["candidate_priority"] = (
        out["ret60"].fillna(-1.0) / out["vol20"].clip(lower=0.01).fillna(0.10)
        + 2.0 * out["intraday_return"].fillna(-1.0)
        + 0.5 * out["gap"].fillna(-1.0)
        + 0.2 * out["close_location"].fillna(0.0)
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
