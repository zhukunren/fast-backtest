"""Small executable reference for the dynamic target-weight curve engine."""

from __future__ import annotations

import numpy as np

from strategies.api import BaseStrategy, FeatureBatch, PanelView, build_shared_panel_feature_graph

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "name": "target_weight_smoke",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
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


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        close = np.asarray(panel.column("close"), dtype=float)
        volume = np.asarray(panel.column("volume"), dtype=float)
        eligible = np.isfinite(close) & (close > 0) & np.isfinite(volume) & (volume > 0)
        return FeatureBatch(columns={"eligible": eligible.astype(bool, copy=False)})


FEATURE_GRAPH = build_shared_panel_feature_graph(
    Strategy,
    graph_id="strategy_library.builtin.target_weight_smoke",
    input_names=("close", "volume"),
    output_names=("eligible",),
    output_dtypes={"eligible": "bool"},
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH
