"""Trend pullback reclaim strategy with six portfolio slots."""

from __future__ import annotations

from strategies.api import BaseStrategy, build_shared_panel_feature_graph, compute_feature_batch, compute_signal_batch
from strategy_library.generated._codex_2026_family_core import (
    FEATURE_COLUMNS,
    compute_family_features,
    compute_family_signals,
)

FAMILY = "trend_pullback"
STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "codex_2026_trend_pullback_6slots",
    "hypothesis": "In a rising medium-term trend, a brief three-day pullback followed by a moving-average reclaim offers a defined continuation entry.",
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
    "market_aggregate_specs": [
        {"source_col": "positive_day", "output_col": "market_positive_fraction", "agg": "mean"},
        {"source_col": "ret_20", "output_col": "market_median_return_20", "agg": "median"},
    ],
    "market_feature_passthrough_cols": [],
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
    "independence": {"signal_family": "trend_pullback", "research_basis": "raw_market_data"},
    "universe_assumption": {
        "source": "config.backtest",
        "locked": False,
        "notes": "Uses the configured growth-board universe without symbol-specific exclusions.",
    },
    "expected_market_regimes": ["constructive growth trend", "orderly pullback and reclaim"],
}
STRATEGY_SEMANTICS = {
    "style": FAMILY,
    "holding_period": "1-6 trading days",
    "market": "configured growth-board universe",
    "timeframe": "daily",
}
STRATEGY_DESCRIPTION = {
    "entry": "Requires a rising medium-term trend, a short three-day pullback, and a close reclaim of the five-day average.",
    "exit": "Exits after six signal bars, a five percent loss from the next-open reference, a six percent gain, or a close below the prior twenty-day low.",
    "ranking": "Ranks clean reclaims by medium-term return, trend persistence, and close quality.",
    "data": "Uses daily OHLCV and amount; execution and portfolio state remain engine-owned.",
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
