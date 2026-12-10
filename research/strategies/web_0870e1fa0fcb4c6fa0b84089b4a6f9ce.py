from __future__ import annotations

import numpy as np

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    SharedBaseRef,
    SharedFeatureGraph,
    SharedFeatureNodeSpec,
    SharedFeatureRef,
    SignalBatch,
    compute_feature_batch,
)

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "daily_breakout_momentum",
    "hypothesis": "Positive multi-period stock momentum may persist and can rank daily candidates.",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
    "cross_section_specs": [],
}

FEATURE_GRAPH = SharedFeatureGraph()
for period in (5, 20, 60):
    node_id = f"stock_return_{period}"
    FEATURE_GRAPH.add_node(
        SharedFeatureNodeSpec(
            node_id=node_id,
            operation_id="pct_change",
            inputs=(SharedBaseRef("close"),),
            output=SharedFeatureRef(f"momentum_ret_{period}", node_id=node_id),
            params={"periods": period},
            required_raw_fields=("close",),
            scope="stock",
            lookback=period,
        )
    )


def _features(frame):
    out = frame.loc[:, ["stock_code", "trade_date"]].copy()
    grouped = frame.groupby("stock_code", sort=False)["close"]
    for period in (5, 20, 60):
        out[f"momentum_ret_{period}"] = grouped.pct_change(period)
    return out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    FEATURE_GRAPH = FEATURE_GRAPH

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        ret_5 = np.asarray(panel.column("momentum_ret_5"), dtype=float)
        ret_20 = np.asarray(panel.column("momentum_ret_20"), dtype=float)
        ret_60 = np.asarray(panel.column("momentum_ret_60"), dtype=float)
        valid = np.isfinite(ret_5) & np.isfinite(ret_20) & np.isfinite(ret_60)
        buy_raw = valid & (ret_20 > 0.0) & (ret_60 > 0.0)
        sell_raw = valid & ((ret_20 < 0.0) | (ret_5 < -0.06))
        score = 0.65 * ret_60 + 0.35 * ret_20
        score = np.where(np.isfinite(score), score, -1.0e9).astype(float, copy=False)
        return SignalBatch(
            buy_raw=buy_raw.astype(bool, copy=False),
            sell_raw=sell_raw.astype(bool, copy=False),
            columns={"candidate_priority": score.copy()},
        )
