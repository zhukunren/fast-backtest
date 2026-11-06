"""Simple deterministic full-universe benchmark, without return optimization."""

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, SignalBatch

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "benchmark_a_share_sma20_20261106",
    "required_fields": ["stock_code", "trade_date", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "purpose": "Performance comparison on every locally available A-share in 2025, not an investment recommendation.",
    "rule": "Above the 20-observation SMA is a daily entry candidate; at or below it is an exit intent. Ties use ascending security code. One shared-cash position, next available bar open.",
    "choice": "Stock-local rolling mean with no cross-stock feature dependency. A moving-average crossover is an alternative, but is not this fixed benchmark rule.",
}
STRATEGY_LIMITS = {}


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel):
        # Input contract guarantees stock_code/trade_date order before rolling.
        close = pd.Series(panel.column("close"), copy=False)
        codes = pd.Series(panel.column("stock_code"), copy=False)
        ma20 = close.groupby(codes, sort=False).transform(lambda values: values.rolling(20, min_periods=20).mean())
        return FeatureBatch(columns={"ma20": ma20.to_numpy(copy=True)})

    def compute_signals(self, panel):
        close = np.asarray(panel.column("close"), dtype=float)
        ma20 = np.asarray(panel.column("ma20"), dtype=float)
        volume = np.asarray(panel.column("volume"), dtype=float)
        return SignalBatch(
            buy_raw=(close > ma20) & (volume > 0),
            sell_raw=close <= ma20,
            columns={"candidate_priority": np.zeros(len(close), dtype=float)},
        )
