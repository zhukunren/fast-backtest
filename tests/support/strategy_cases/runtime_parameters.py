"""Minimal reload/parameter-capture fixture."""

import os

import numpy as np

from strategies.api import BaseStrategy, FeatureBatch, SignalBatch


class Strategy(BaseStrategy):
    STRATEGY_META = {
        "strategy_contract_version": "2.0",
        "execution_mode": "panel",
        "sort_spec": ["-score"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 1,
        "runtime_parameters": {"squeeze_quantile": float(os.environ.get("CVSR_SQUEEZE_QUANTILE", "0.42"))},
    }

    def compute_features(self, panel):
        return FeatureBatch(columns={"score": np.zeros(panel.row_count)})

    def compute_signals(self, panel):
        empty = np.zeros(panel.row_count, dtype=bool)
        return SignalBatch(buy_raw=empty, sell_raw=empty)
