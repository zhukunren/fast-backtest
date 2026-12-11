"""Minimal object-column fixture, exercised with multiple market codes."""

import numpy as np

from strategies.api import BaseStrategy, FeatureBatch, SignalBatch


class Strategy(BaseStrategy):
    STRATEGY_META = {
        "strategy_contract_version": "2.0",
        "execution_mode": "panel",
        "sort_spec": ["-score"],
        "portfolio_num_j": 2,
        "portfolio_num_i": 2,
    }

    def compute_features(self, panel):
        # A sealed panel is stock/date sorted; pct_change resets for each stock.
        change = panel.series("close").groupby(panel.stock_id_by_row, sort=False).pct_change().fillna(0.0)
        return FeatureBatch(
            columns={"cluster_id": np.where(change.to_numpy() > 0, "rising", "falling"), "score": change.to_numpy()}
        )

    def compute_signals(self, panel):
        score = panel.column("score")
        return SignalBatch(buy_raw=score > 0, sell_raw=score < 0)
