"""Neutral authoring start. Select formulas and parameters from the task contract."""

from strategies.api import FeatureBatch, SignalBatch

from strategy_lab.api import BatchSignalStrategy

BATCH_SPEC = {
    "schema_version": 1,
    "name": "new_research",
    "description": "Replace with the causal hypothesis and the chosen information roles.",
    "capabilities": [],
    "feature_parameters": [],
    "parameter_grid": {},
}


class Strategy(BatchSignalStrategy):
    STRATEGY_META = {
        "strategy_contract_version": "2.0",
        "execution_mode": "panel",
        "feature_scope": "stock",
        "name": "new_research",
        "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
        "sort_spec": ["-score"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 1,
        "strategy_parameter_specs": {},
    }

    @staticmethod
    def build_features(panel, feature_parameters) -> FeatureBatch:
        raise NotImplementedError("Author causal aligned features and declare their variable parameters.")

    def compute_signals(self, panel) -> SignalBatch:
        raise NotImplementedError("Author entry, exit and finite priority using the available features.")
