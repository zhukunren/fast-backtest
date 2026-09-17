"""Standalone Web reference for the dynamic target-weight curve engine."""
from __future__ import annotations

import numpy as np

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    build_shared_panel_feature_graph,
)


STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "name": "target_weight_reference",
    "hypothesis": "Keep a fixed partial account allocation in eligible daily equities.",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "universe_assumption": {"source": "runtime", "filters": {"exclude_bj": True}},
    "validation": {
        "purpose": "dynamic_target_weight_engine_reference",
        "train_period": ["2025-01-02", "2025-02-14"],
        "test_period": ["2025-02-17", "2025-03-31"],
        "future_prediction_claim": False,
    },
    "expected_market_regimes": ["all"],
    "portfolio_construction": {
        "mode": "target_weight",
        "allocation_method": "equal_weight",
        "eligibility_col": "eligible",
        "target_exposure": 0.3,
        "max_positions": 1,
        "rebalance_frequency": "daily",
        "decision_timing": "close",
        "execution_timing": "next_open",
        "retry_policy": "next_session",
    },
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {
    "strategy_type": "portfolio_reference",
    "timeframe": "daily",
    "portfolio_semantics": "absolute_target_weight",
}

STRATEGY_DESCRIPTION = {
    "entry": "Use the dynamic target-weight engine to hold eligible names at 30% total exposure.",
    "exit": "The engine sells names omitted from a later target.",
    "ranking": "No TopN or signal ranking is used.",
    "risk": "The engine retains 70% target cash and enforces execution constraints.",
}


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        close = np.asarray(panel.column("close"), dtype=float)
        volume = np.asarray(panel.column("volume"), dtype=float)
        eligible = np.isfinite(close) & (close > 0) & np.isfinite(volume) & (volume > 0)
        return FeatureBatch(columns={"eligible": eligible.astype(bool, copy=False)})


FEATURE_GRAPH = build_shared_panel_feature_graph(
    Strategy,
    graph_id="web.strategy_library.target_weight_reference.strategy",
    input_names=("close", "volume"),
    output_names=("eligible",),
    output_dtypes={"eligible": "bool"},
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH
