from __future__ import annotations

import numpy as np

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch


STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "top_n": 1,
    "sort_spec": ["-score"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
}


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return FeatureBatch(
            columns={"score": np.ones(panel.row_count, dtype=np.float64)}
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        buy = np.zeros(panel.row_count, dtype=bool)
        sell = np.zeros(panel.row_count, dtype=bool)
        for stock_id in range(int(panel.stock_id_by_row[-1]) + 1 if panel.row_count else 0):
            stock_slice = panel.stock_slice(stock_id)
            if stock_slice.start == stock_slice.stop:
                continue
            buy[stock_slice.start] = True
            sell[stock_slice.stop - 1] = True
        return SignalBatch(buy_raw=buy, sell_raw=sell, columns={})
