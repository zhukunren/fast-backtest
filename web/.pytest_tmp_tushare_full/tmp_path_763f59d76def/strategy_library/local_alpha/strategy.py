import pandas as pd
from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from strategies.api import BaseStrategy, compute_feature_batch, compute_signal_batch

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "sort_spec": ["-score"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
}

def _compute_features(panel: pd.DataFrame) -> pd.DataFrame:
    return panel.copy()

def _compute_signals(panel: pd.DataFrame):
    out = panel.copy()
    out["score"] = 2.0
    buy_cond = out["close"].notna().fillna(False)
    sell_cond = out["close"].isna().fillna(False)
    return buy_cond, sell_cond, out

class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(
            panel,
            _compute_features,
            strategy_meta=self.STRATEGY_META,
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_signals)
