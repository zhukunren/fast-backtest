"""Time-series features -> framework cross-section -> parameterized decisions."""

import numpy as np
from strategies.api import FeatureBatch, SignalBatch, stock_pct_change

from strategy_lab.api import BatchSignalStrategy

BATCH_SPEC = {
    "schema_version": 1,
    "name": "cross_section_momentum",
    "description": "Framework-owned complete-date percentile ranking with explicit sample semantics.",
    "capabilities": ["time_series_rules", "panel_features", "cross_section", "panel_signals", "typed_parameters"],
    "feature_parameters": ["lookback"],
    "parameter_grid": {
        "lookback": [5, 10, 20, 40],
        "entry_percentile": [0.5, 0.6, 0.7, 0.8, 0.9],
        "exit_percentile": [0.1, 0.2, 0.3, 0.4],
    },
}


def accept_parameters(parameters):
    return parameters["exit_percentile"] < parameters["entry_percentile"]


class Strategy(BatchSignalStrategy):
    STRATEGY_META = {
        "strategy_contract_version": "2.0",
        "execution_mode": "panel",
        "feature_scope": "stock",
        "name": "Batch cross-section reference",
        "required_fields": ["open", "high", "low", "close", "volume"],
        "sort_spec": ["-score"],
        "portfolio_num_j": 3,
        "portfolio_num_i": 2,
        "strategy_parameter_specs": {
            "lookback": {"type": "int", "default": 20, "min": 2, "max": 500},
            "entry_percentile": {"type": "float", "default": 0.8, "min": 0.0, "max": 1.0},
            "exit_percentile": {"type": "float", "default": 0.2, "min": 0.0, "max": 1.0},
        },
        "cross_section_specs": [
            {
                "method": "rank",
                "source_col": "batch_momentum",
                "pct_col": "batch_momentum_pct",
                "ascending": True,
                "rank_method": "average",
                "denominator": "valid",
                "group_by": [],
                "sample": {
                    "population": "eligible",
                    "mask_col": "",
                    "missing": "drop",
                    "finite_only": True,
                    "group_missing": "drop",
                },
            }
        ],
    }

    @staticmethod
    def build_features(panel, feature_parameters):
        return FeatureBatch(
            columns={
                "batch_momentum": stock_pct_change(
                    panel.column("close"), panel.stock_id_by_row, periods=feature_parameters["lookback"]
                )
            }
        )

    def compute_signals(self, panel):
        percentile = panel.column("batch_momentum_pct")
        valid = np.isfinite(percentile)
        return SignalBatch(
            buy_raw=valid & (percentile >= self.parameters["entry_percentile"]),
            sell_raw=valid & (percentile <= self.parameters["exit_percentile"]),
            columns={"score": percentile.copy()},
        )
