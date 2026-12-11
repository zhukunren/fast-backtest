"""Oversold rebound entries inside a confirmed long-term uptrend."""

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
    "name": "uptrend_oversold_rebound_3x3",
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
    "hypothesis": "A short, sharp pullback in a stock whose long-term trend remains positive may mean-revert; wait for a positive close-to-close reversal before entry.",
    "universe_assumption": {"source": "runtime"},
    "expected_market_regimes": ["sideways-to-rising market with recoverable pullbacks"],
}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    grouped = df.groupby("stock_code", sort=False, observed=True)
    close = df["close"].astype(float)
    ret1 = grouped["close"].pct_change(1)
    ret3 = grouped["close"].pct_change(3)
    ret5 = grouped["close"].pct_change(5)
    ret20 = grouped["close"].pct_change(20)
    ma20 = grouped["close"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    ma60 = grouped["close"].transform(lambda s: s.rolling(60, min_periods=60).mean())
    vol20 = grouped["close"].transform(lambda s: s.pct_change().rolling(20, min_periods=15).std())
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    out["ret1"] = ret1
    out["ret3"] = ret3
    out["ret5"] = ret5
    out["ret20"] = ret20
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["vol20"] = vol20
    out["rebound_score"] = ret1 / vol20.clip(lower=0.01)
    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    buy = (
        (out["close"] > out["ma60"])
        & (out["ma20"] > out["ma60"] * 1.02)
        & (out["ret20"] > 0.25)
        & (out["ret5"] < -0.04)
        & (out["ret5"] > -0.15)
        & (out["ret1"] > 0.035)
        & (out["ret3"] < -0.02)
        & (out["vol20"] < 0.06)
    )
    sell = (out["close"] < out["ma60"] * 0.97) | (out["ret5"] > 0.10) | (out["ret3"] < -0.10)
    out["candidate_priority"] = (
        out["rebound_score"].fillna(-100.0)
        + out["ret20"].fillna(-1.0) / out["vol20"].clip(lower=0.01).fillna(0.1) * 0.25
    )
    return buy.fillna(False).astype(bool), sell.fillna(False).astype(bool), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
