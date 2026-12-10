"""Deterministic full-market MA5/MA20 crossover timing benchmark."""

import numpy as np

from strategies.api import BaseStrategy, FeatureBatch, SignalBatch, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "benchmark_a_share_dual_ma_5_20_20261117",
    "required_fields": ["stock_code", "trade_date", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "purpose": "Measure five-year full-market backtest stages with a fixed dual moving-average rule.",
    "rule": "Buy on MA5 crossing above MA20; sell on MA5 crossing below MA20. Equal candidate priority uses the framework security-code tie break. Three groups of two slots.",
    "choice": "Stock-local batch-array rolling means and shift with no external market inputs. The pandas grouped implementation is the equivalence reference; MA5/MA20 parameters remain fixed.",
}
STRATEGY_LIMITS = {}


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel):
        # The panel contract supplies stable stock_code/trade_date order.
        close = np.asarray(panel.column("close"), dtype=np.float64)
        stock_ids = panel.stock_id_by_row
        ma5 = stock_rolling(close, stock_ids, 5, min_periods=5)
        ma20 = stock_rolling(close, stock_ids, 20, min_periods=20)
        previous_spread = stock_shift(ma5 - ma20, stock_ids, 1)
        return FeatureBatch(columns={"ma5": ma5, "ma20": ma20, "previous_ma_spread": previous_spread})

    def compute_signals(self, panel):
        ma5 = np.asarray(panel.column("ma5"), dtype=float)
        ma20 = np.asarray(panel.column("ma20"), dtype=float)
        previous = np.asarray(panel.column("previous_ma_spread"), dtype=float)
        return SignalBatch(
            buy_raw=(ma5 > ma20) & (previous <= 0),
            sell_raw=(ma5 < ma20) & (previous >= 0),
            columns={"candidate_priority": np.zeros(len(ma5), dtype=float)},
        )
