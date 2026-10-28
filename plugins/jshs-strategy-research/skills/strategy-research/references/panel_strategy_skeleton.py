"""Reference-only V1 panel strategy skeleton for Codex authoring.

This file is an interface example, not a production strategy and not a
benchmark result. Copy the shape into a new local generated module and replace
the causal feature and signal hooks.
Empty signals and disabled switches are interface placeholders, not a preference
for or against any indicator, cross-sectional method, market state or timing.
"""

from __future__ import annotations

import pandas as pd

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    SignalBatch,
    compute_feature_batch,
    compute_signal_batch,
)

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "codex_reference_panel_strategy",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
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
    "entry": "Replace with a causal entry hypothesis.",
    "exit": "Replace with a causal exit hypothesis.",
    "ranking": "Replace with a finite numeric candidate-priority rule.",
}
STRATEGY_LIMITS: dict[str, int] = {}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    """Return aligned, row-preserving author-owned features.

    For custom cross-stock formulas choose feature_scope="cross_section" first;
    the six built-in transforms are not a formula whitelist. Compute causal
    samples here and fill outputs back to all original rows under unique names.
    Read universe_eligible from the outer PanelView when required; do not assume
    df has an ordinary eligibility column. Framework inputs stay protected.
    No extra market specs are needed.
    """
    return df.loc[:, ["trade_date", "stock_code"]].copy()


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    """Return aligned raw intent and a finite numeric candidate priority."""
    out = df.copy()
    out["candidate_priority"] = 0.0
    buy_raw = pd.Series(False, index=out.index, dtype=bool)
    sell_raw = pd.Series(False, index=out.index, dtype=bool)
    return buy_raw, sell_raw, out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
