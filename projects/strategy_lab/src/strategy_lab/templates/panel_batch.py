"""Editable batch definition. This reference formula is not a performance claim."""

import numpy as np
from strategies.api import FeatureBatch, SignalBatch, stock_pct_change, stock_rolling

from strategy_lab.api import BatchSignalStrategy

BATCH_SPEC = {
    "schema_version": 1,
    "name": "trend_pullback",
    "description": "Deterministic parameter sweep of a causal signal template.",
    "capabilities": ["time_series_rules", "panel_features", "panel_signals", "typed_parameters"],
    "feature_parameters": ["lookback"],
    "parameter_grid": {
        "lookback": [5, 10, 20, 40],
        "entry_bp": [100, 200, 300, 500, 800],
        "exit_bp": [-500, -300, -100, 0],
    },
}


def accept_parameters(parameters):
    return parameters["exit_bp"] < parameters["entry_bp"]


class Strategy(BatchSignalStrategy):
    STRATEGY_META = {
        "strategy_contract_version": "2.0",
        "execution_mode": "panel",
        "feature_scope": "stock",
        "name": "Batch trend/pullback reference",
        "required_fields": ["open", "high", "low", "close", "volume"],
        "sort_spec": ["-score"],
        "portfolio_num_j": 3,
        "portfolio_num_i": 2,
        "strategy_parameter_specs": {
            "lookback": {"type": "int", "default": 20, "min": 2, "max": 500},
            "entry_bp": {"type": "int", "default": 300, "min": -10000, "max": 10000},
            "exit_bp": {"type": "int", "default": -100, "min": -10000, "max": 10000},
        },
    }

    @staticmethod
    def build_features(panel, feature_parameters):
        close = panel.column("close")
        stocks = panel.stock_id_by_row
        window = feature_parameters["lookback"]
        return FeatureBatch(
            columns={
                "batch_mean": stock_rolling(close, stocks, window=window, min_periods=window, mode="mean"),
                "batch_return_bp": stock_pct_change(close, stocks, periods=window) * 10000.0,
            }
        )

    def compute_signals(self, panel):
        returns = panel.column("batch_return_bp")
        mean = panel.column("batch_mean")
        close = panel.column("close")
        valid = np.isfinite(returns) & np.isfinite(mean)
        return SignalBatch(
            buy_raw=valid & (returns >= self.parameters["entry_bp"]) & (close > mean),
            sell_raw=valid & ((returns <= self.parameters["exit_bp"]) | (close < mean)),
            columns={"score": returns.copy()},
        )
