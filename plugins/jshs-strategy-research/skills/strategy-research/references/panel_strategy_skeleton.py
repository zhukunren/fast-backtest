"""Reference-only V1 panel strategy skeleton for Codex authoring.

This file is an interface example, not a production strategy and not a
benchmark result. Copy the shape into a new local generated module and replace
the causal feature and signal hooks.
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
    "name": "codex_reference_panel_strategy",
    "required_fields": [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
    ],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
    "use_market_features": False,
    "market_rank_specs": [],
    "market_aggregate_specs": [],
    "market_feature_passthrough_cols": [],
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {
    "strategy_type": "rule",
    "market": "A_share",
    "timeframe": "daily",
}

STRATEGY_DESCRIPTION = {
    "entry": "Replace with a causal entry hypothesis.",
    "exit": "Replace with a causal exit hypothesis.",
    "ranking": "Replace with a finite numeric candidate-priority rule.",
}
STRATEGY_LIMITS: dict[str, int] = {}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    """Return aligned, row-preserving feature columns for the complete panel."""
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    ordered = df.loc[:, ["trade_date", "stock_code", "close"]].copy()
    ordered["_row_order"] = range(len(ordered))
    ordered = ordered.sort_values(
        ["stock_code", "trade_date", "_row_order"],
        kind="mergesort",
    )
    ordered["_close"] = pd.to_numeric(ordered["close"], errors="coerce")
    previous_close = ordered.groupby("stock_code", sort=False)["_close"].shift(1)
    previous_close = previous_close.mask(previous_close.eq(0.0))
    ordered["_momentum_1"] = (
        ordered["_close"].div(previous_close) - 1.0
    ).astype("float64")
    out["momentum_1"] = (
        ordered.sort_values("_row_order", kind="mergesort")["_momentum_1"]
        .to_numpy()
    )
    return out


def _compute_panel_signals(
    df: pd.DataFrame,
) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    """Return aligned raw intent and a finite numeric candidate priority."""
    out = df.copy()
    priority = pd.to_numeric(out["momentum_1"], errors="coerce").fillna(-1.0e9)
    out["candidate_priority"] = priority.astype("float64")
    buy_raw = (priority > 0.0).astype(bool)
    sell_raw = (priority < -0.02).astype(bool)
    return buy_raw, sell_raw, out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(
            panel,
            _compute_panel_features,
            strategy_meta=self.STRATEGY_META,
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
