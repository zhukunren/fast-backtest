"""REFERENCE_ONLY: Filter new buys with a causal index-level timing signal.

Supply the declared index history or board history/membership; identifiers are examples.
Inspect declared configuration, aligned feature columns, raw intent and actual execution diagnostics.
Compile success alone does not establish data availability, execution support or investment performance.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    SignalBatch,
    build_index_time_ok,
    compute_feature_batch,
    compute_signal_batch,
)

REFERENCE_ONLY = True
EXAMPLE_KIND = "requires_market_inputs"
STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "example_index_timing",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
    "use_index_timing": True,
    "index_code": "399006.SZ",
    "index_timing_columns": ["trade_date", "close", "volume", "high", "low", "open"],
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
    "hypothesis": "Interface demonstration using causal historical change; choose formulas for the actual task.",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {"purpose": "Filter new buys with a causal index-level timing signal."}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    # The full input is sorted by stock_code and trade_date; retain its exact index.
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False)
    out["momentum"] = grouped["close"].pct_change(periods=5, fill_method=None)
    out["eligible"] = (np.isfinite(out["momentum"]) & (out["momentum"] > 0)).astype(bool)
    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy(deep=False)
    out["candidate_priority"] = out["momentum"]
    buy = out["eligible"] & np.isfinite(out["candidate_priority"])
    sell = (out["momentum"] < 0).fillna(False)
    return buy, sell, out


def build_index_timing_signal(frame: pd.DataFrame) -> pd.Series:
    ordered = frame.sort_values("trade_date", kind="mergesort")
    average = ordered["close"].rolling(20, min_periods=20).mean()
    return (ordered["close"] >= average).fillna(False).reindex(frame.index)


def build_time_ok(stock_code: str) -> pd.DataFrame:
    return build_index_time_ok(
        strategy_meta=STRATEGY_META, build_index_timing_signal=build_index_timing_signal, stock_code=stock_code
    )


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)

    build_time_ok = staticmethod(build_time_ok)
