"""REFERENCE_ONLY: Join auxiliary observations only after their declared availability date.

Standard sessions cannot execute this declaration; a connected provider/engine is required.
Inspect declared configuration, aligned feature columns, raw intent and actual execution diagnostics.
Compile success alone does not establish data availability, execution support or investment performance.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    SignalBatch,
    compute_feature_batch,
    compute_signal_batch,
)

REFERENCE_ONLY = True
EXAMPLE_KIND = "schema_only"
STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "example_point_in_time_data",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
    "auxiliary_data_specs": [
        {
            "dataset": "financial_reports",
            "fields": ["net_profit"],
            "key_columns": ["stock_code"],
            "available_at_column": "available_at",
            "available_at_output_col": "aux_available_at",
            "join_policy": "asof_backward",
            "required": True,
        }
    ],
    "hypothesis": "Interface demonstration using causal historical change; choose formulas for the actual task.",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {"purpose": "Join auxiliary observations only after their declared availability date."}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    # The full input is sorted by stock_code and trade_date; retain its exact index.
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False)
    out["momentum"] = grouped["close"].pct_change(periods=5, fill_method=None)
    out["eligible"] = (np.isfinite(out["momentum"]) & (out["momentum"] > 0)).astype(bool)
    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy(deep=False)
    out["candidate_priority"] = out["momentum"]
    buy = out["eligible"] & np.isfinite(out["candidate_priority"])
    sell = (out["momentum"] < 0).fillna(False)
    return buy, sell, out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
