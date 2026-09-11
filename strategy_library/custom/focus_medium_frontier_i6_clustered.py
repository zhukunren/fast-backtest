from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch
from strategies.api import build_shared_panel_feature_graph


class Strategy(BaseStrategy):
    USE_SHARED_FEATURE_PLAN = True
    STRATEGY_META = {
        "strategy_contract_version": "2.0",
        "execution_mode": "panel",
        "top_n": 4,
        "sort_spec": ["-score"],
        "portfolio_num_j": 2,
        "portfolio_num_i": 2,
        "use_index_timing": False,
        "use_board_timing": False,
        "require_board_member": False,
        "risk_control": {
            "enable_nv": False,
            "enable_dd": False,
        },
    }

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        stock_ids = pd.Series(panel.stock_id_by_row, copy=False)
        close = panel.series("close").astype(float)
        volume = panel.series("volume").astype(float)
        grouped_close = close.groupby(stock_ids, sort=False)
        ma20 = (
            grouped_close.rolling(20, min_periods=20)
            .mean()
            .reset_index(level=0, drop=True)
        )
        ma60 = (
            grouped_close.rolling(60, min_periods=60)
            .mean()
            .reset_index(level=0, drop=True)
        )
        ret20 = grouped_close.pct_change(20)
        ret60 = grouped_close.pct_change(60)
        vol_ratio = volume / (
            volume.groupby(stock_ids, sort=False)
            .rolling(30, min_periods=30)
            .mean()
            .reset_index(level=0, drop=True)
        )

        trend = np.select(
            [ret20.gt(0.08), ret20.lt(0.0)],
            ["frontier_momentum", "frontier_repair"],
            default="frontier_base",
        )
        activity = np.where(vol_ratio.gt(1.35), "active", "normal")
        cluster_id = (
            pd.Series(trend).astype(str)
            + "_"
            + pd.Series(activity).astype(str)
        )

        score = (
            ret20.fillna(0.0) * 0.55
            + ret60.fillna(0.0) * 0.30
            + (vol_ratio.fillna(1.0) - 1.0) * 0.15
        )
        return FeatureBatch(
            columns={
                "cluster_id": cluster_id.to_numpy(copy=False),
                "frontier_ma20": ma20.to_numpy(copy=False),
                "frontier_ma60": ma60.to_numpy(copy=False),
                "frontier_ret20": ret20.to_numpy(copy=False),
                "score": score.to_numpy(copy=False),
            }
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        close = np.asarray(panel.column("close"), dtype=float)
        ma20 = np.asarray(panel.column("frontier_ma20"), dtype=float)
        ma60 = np.asarray(panel.column("frontier_ma60"), dtype=float)
        ret20 = np.asarray(panel.column("frontier_ret20"), dtype=float)
        return SignalBatch(
            buy_raw=np.asarray(
                (close > ma20) & (ma20 > ma60) & (ret20 > 0.02),
                dtype=bool,
            ),
            sell_raw=np.asarray((close < ma20) | (ret20 < -0.06), dtype=bool),
            columns={},
        )


FEATURE_GRAPH = build_shared_panel_feature_graph(
    Strategy,
    graph_id="custom.focus_medium_frontier_i6_clustered",
    input_names=("close", "volume"),
    output_names=(
        "cluster_id",
        "frontier_ma20",
        "frontier_ma60",
        "frontier_ret20",
        "score",
    ),
    output_dtypes={"cluster_id": "object"},
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH
