from __future__ import annotations

import numpy as np

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    FeatureGraph,
    PanelView,
    SignalBatch,
    StandardStockKernel,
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
    "use_market_features": False,
    "market_rank_specs": [],
    "market_aggregate_specs": [],
    "market_feature_passthrough_cols": [],
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

FEATURE_GRAPH = FeatureGraph()
for period in (5, 20, 60):
    output_name = f"graph_return_{period}"
    FEATURE_GRAPH.add(
        node_id=f"stock_return_{period}",
        outputs=(output_name,),
        inputs=("close",),
        kernel=StandardStockKernel(
            operation="pct_change",
            input_names=("close",),
            output_name=output_name,
            periods=period,
        ),
        scope="stock",
        lookback=period,
        parallel_safe=True,
        backend="native",
    )


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    FEATURE_GRAPH = FEATURE_GRAPH

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return FeatureBatch(
            columns={
                f"momentum_ret_{period}": np.asarray(
                    panel.column(f"graph_return_{period}"), dtype=float
                ).copy()
                for period in (5, 20, 60)
            }
        )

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