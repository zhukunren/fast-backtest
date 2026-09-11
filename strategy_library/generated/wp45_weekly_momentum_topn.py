"""Weekly causal momentum rotation used for the WP-45 TopN validation slice."""
from __future__ import annotations
from strategies.api import build_shared_panel_feature_graph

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


STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "name": "wp45_weekly_momentum_topn",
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
    "portfolio_num_j": 2,
    "portfolio_num_i": 5,
    "use_market_features": False,
    "market_rank_specs": [],
    "market_aggregate_specs": [],
    "market_feature_passthrough_cols": [],
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {
        "enable_nv": False,
        "enable_dd": False,
    },
}

STRATEGY_SEMANTICS = {
    "strategy_type": "rule",
    "market": "A_share",
    "timeframe": "daily",
}

STRATEGY_DESCRIPTION = {
    "summary": "Weekly rotation ranked by trailing 20-session momentum.",
}
STRATEGY_LIMITS: dict[str, int] = {}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    close = pd.to_numeric(df["close"], errors="raise")
    prior_close = close.groupby(df["stock_code"], sort=False).shift(20)
    momentum_20 = close.div(prior_close).sub(1.0)
    out["candidate_priority"] = (
        momentum_20.replace([np.inf, -np.inf], np.nan).fillna(0.0).astype(float)
    )
    return out


def _compute_panel_signals(
    df: pd.DataFrame,
) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    out["candidate_priority"] = pd.to_numeric(
        out["candidate_priority"],
        errors="raise",
    ).astype(float)
    weekday = out["trade_date"].dt.dayofweek
    buy_cond = weekday.eq(4)
    sell_cond = weekday.eq(0)
    return buy_cond.astype(bool), sell_cond.astype(bool), out


class Strategy(BaseStrategy):
    USE_SHARED_FEATURE_PLAN = True
    USE_SHARED_FEATURE_PLAN = True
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



FEATURE_GRAPH = build_shared_panel_feature_graph(
    Strategy,
    graph_id="strategy_library.generated.wp45_weekly_momentum_topn",
    input_names=("open", "high", "low", "close", "volume"),
    output_names=("candidate_priority",),
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH
