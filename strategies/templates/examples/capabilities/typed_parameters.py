"""REFERENCE_ONLY: Declare validated defaults, bounds, choices, and reproducible runtime overrides.

Base OHLCV panel; demonstration formulas are not a preferred investment method.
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
    resolve_declared_parameters,
)

REFERENCE_ONLY = True
EXAMPLE_KIND = "executable_panel"
STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "example_typed_parameters",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
    "strategy_parameter_specs": {
        "lookback": {
            "type": "int",
            "default": 20,
            "min": 2,
            "max": 500,
            "description": "Historical change window, in trading sessions.",
        }
    },
    "runtime_parameters": {},
    "hypothesis": "Interface demonstration using causal historical change; choose formulas for the actual task.",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {"purpose": "Declare validated defaults, bounds, choices, and reproducible runtime overrides."}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    # The full input is sorted by stock_code and trade_date; retain its exact index.
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False)
    out["momentum"] = grouped["close"].pct_change(
        periods=resolve_declared_parameters(STRATEGY_META)["lookback"], fill_method=None
    )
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
