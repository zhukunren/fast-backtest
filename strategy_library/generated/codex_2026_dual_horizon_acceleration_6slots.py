"""Dual-horizon momentum acceleration strategy with six slots."""

from __future__ import annotations

from strategies.api import BaseStrategy, build_shared_panel_feature_graph, compute_feature_batch, compute_signal_batch
from strategy_library.generated._codex_2026_family_core import (
    FEATURE_COLUMNS,
    compute_family_features,
    compute_family_signals,
)

FAMILY = "dual_horizon_acceleration"
STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "codex_2026_dual_horizon_acceleration_6slots",
    "hypothesis": "Simultaneous five-day, twenty-day, and sixty-day strength with near-term acceleration favors persistent leaders rather than isolated single-day spikes.",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "price_columns": ["amount"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "use_market_features": True,
    "market_rank_specs": [
        {
            "feature_col": "family_score",
            "rank_col": "family_rank",
            "pct_col": "family_percentile",
            "count_col": "family_rank_count",
            "ascending": False,
        }
    ],
    "market_aggregate_specs": [],
    "market_feature_passthrough_cols": [],
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
    "independence": {"signal_family": "dual_horizon_acceleration", "research_basis": "raw_market_data"},
    "universe_assumption": {
        "source": "config.backtest",
        "locked": False,
        "notes": "Uses the configured growth-board universe without symbol-specific exclusions.",
    },
    "expected_market_regimes": ["persistent multi-week momentum", "accelerating leaders"],
}
STRATEGY_SEMANTICS = {
    "style": FAMILY,
    "holding_period": "up to 14 trading days",
    "market": "configured growth-board universe",
    "timeframe": "daily",
}
STRATEGY_DESCRIPTION = {
    "entry": "Requires positive acceleration in the latest five-day return alongside strong twenty- and sixty-day returns, a close above the twenty-day average, and adequate participation. The hypothesis is stock-local momentum persistence.",
    "exit": "Exits after fourteen signal bars, a twelve percent loss from the next-open reference, a twenty percent gain, or a close below the prior twenty-day low.",
    "ranking": "Combines recent acceleration with medium- and long-horizon strength and close quality.",
    "data": "Uses daily OHLCV and amount; it requests no index or board timing data.",
}
STRATEGY_LIMITS = {"max_rolling_window": 60, "max_conditions": 40}


def _compute_panel_features(frame):
    return compute_family_features(frame, FAMILY)


def _compute_panel_signals(frame):
    return compute_family_signals(frame, FAMILY)


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel):
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel):
        return compute_signal_batch(panel, _compute_panel_signals)


Strategy.FEATURE_GRAPH = build_shared_panel_feature_graph(
    Strategy,
    graph_id=STRATEGY_META["name"],
    input_names=("open", "high", "low", "close", "volume", "amount"),
    output_names=FEATURE_COLUMNS,
)
