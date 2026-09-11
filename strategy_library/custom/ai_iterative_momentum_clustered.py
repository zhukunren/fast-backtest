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
        high = panel.series("high").astype(float)
        low = panel.series("low").astype(float)
        volume = panel.series("volume").astype(float)

        ret10 = close.groupby(stock_ids, sort=False).pct_change(10)
        ret40 = close.groupby(stock_ids, sort=False).pct_change(40)
        breakout = close / (
            high.groupby(stock_ids, sort=False)
            .rolling(40, min_periods=40)
            .max()
            .reset_index(level=0, drop=True)
        ) - 1.0
        drawup = close / (
            low.groupby(stock_ids, sort=False)
            .rolling(20, min_periods=20)
            .min()
            .reset_index(level=0, drop=True)
        ) - 1.0
        vol_ratio = volume / (
            volume.groupby(stock_ids, sort=False)
            .rolling(20, min_periods=20)
            .mean()
            .reset_index(level=0, drop=True)
        )

        momentum = np.select(
            [ret40.gt(0.18), ret40.lt(0.02)],
            ["ai_acceleration", "ai_reset"],
            default="ai_rotation",
        )
        volatility = np.where(drawup.gt(0.18), "extended", "balanced")
        cluster_id = (
            pd.Series(momentum).astype(str)
            + "_"
            + pd.Series(volatility).astype(str)
        )

        score = (
            ret10.fillna(0.0) * 0.35
            + ret40.fillna(0.0) * 0.45
            + breakout.fillna(-0.10) * 0.10
            + (vol_ratio.fillna(1.0) - 1.0) * 0.10
        )
        return FeatureBatch(
            columns={
                "ai_breakout": breakout.to_numpy(copy=False),
                "ai_ret10": ret10.to_numpy(copy=False),
                "ai_ret40": ret40.to_numpy(copy=False),
                "cluster_id": cluster_id.to_numpy(copy=False),
                "score": score.to_numpy(copy=False),
            }
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        ret10 = np.asarray(panel.column("ai_ret10"), dtype=float)
        ret40 = np.asarray(panel.column("ai_ret40"), dtype=float)
        breakout = np.asarray(panel.column("ai_breakout"), dtype=float)
        return SignalBatch(
            buy_raw=np.asarray(
                (ret10 > 0.0) & (ret40 > 0.05) & (breakout > -0.08),
                dtype=bool,
            ),
            sell_raw=np.asarray((ret10 < -0.08) | (ret40 < -0.02), dtype=bool),
            columns={},
        )


FEATURE_GRAPH = build_shared_panel_feature_graph(
    Strategy,
    graph_id="custom.ai_iterative_momentum_clustered",
    input_names=("close", "high", "low", "volume"),
    output_names=("ai_breakout", "ai_ret10", "ai_ret40", "cluster_id", "score"),
    output_dtypes={"cluster_id": "object"},
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH
