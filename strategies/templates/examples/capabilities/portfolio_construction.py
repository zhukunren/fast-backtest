"""REFERENCE_ONLY: Declare rebalance, cash, concentration, normalization, and turnover policy.

Base OHLCV panel; demonstration formulas are not a preferred investment method.
Inspect declared configuration, actual targets, fills and account ledger.
Compile success alone does not establish data availability, execution support or investment performance.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, compute_feature_batch

REFERENCE_ONLY = True
EXAMPLE_KIND = "executable_panel"
STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "example_portfolio_construction",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
    "portfolio_construction": {
        "mode": "target_weight",
        "rebalance_frequency": "daily",
        "cash_buffer": 0.0,
        "max_single_weight": None,
        "max_turnover": None,
        "normalize_weights": False,
        "allocation_method": "equal_weight",
        "target_exposure": 0.6,
        "max_positions": 3,
        "retry_policy": "next_session",
        "decision_timing": "close",
        "execution_timing": "next_open",
        "eligibility_col": "eligible",
    },
    "hypothesis": "Interface demonstration using causal historical change; choose formulas for the actual task.",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {"purpose": "Declare rebalance, cash, concentration, normalization, and turnover policy."}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    # The full input is sorted by stock_code and trade_date; retain its exact index.
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False)
    out["momentum"] = grouped["close"].pct_change(periods=5, fill_method=None)
    out["eligible"] = (np.isfinite(out["momentum"]) & (out["momentum"] > 0)).astype(bool)
    return out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)
