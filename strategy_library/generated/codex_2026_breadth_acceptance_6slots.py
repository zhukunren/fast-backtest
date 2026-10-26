"""Moderate-breadth growth acceptance with six concurrent portfolio slots."""

from __future__ import annotations

from strategies.api import BaseStrategy, build_shared_panel_feature_graph, compute_feature_batch, compute_signal_batch
from strategy_library.generated._codex_2026_family_core import (
    FEATURE_COLUMNS,
    compute_family_features,
    compute_family_signals,
)

FAMILY = "breadth_acceptance"
STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "codex_2026_breadth_acceptance_6slots",
    "hypothesis": "Growth-board impulse leaders have better short-term follow-through when broad participation is constructive but not indiscriminately overheated.",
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
        {"source_col": "strong_day", "output_col": "market_strong_fraction", "agg": "mean"},
        {"source_col": "limit_like_day", "output_col": "market_limit_fraction", "agg": "mean"},
        {"source_col": "ret_20", "output_col": "market_median_return_20", "agg": "median"},
    ],
    "market_feature_passthrough_cols": [],
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
    "independence": {"signal_family": "market_breadth_confirmed_range_acceptance", "research_basis": "raw_market_data"},
    "universe_assumption": {
        "source": "config.backtest",
        "locked": False,
        "notes": "Uses the configured growth-board universe without symbol-specific exclusions.",
    },
    "expected_market_regimes": ["constructive growth breadth", "selective early recovery"],
}
STRATEGY_SEMANTICS = {
    "style": FAMILY,
    "holding_period": "up to 12 trading days",
    "market": "configured growth-board universe",
    "timeframe": "daily",
}
STRATEGY_DESCRIPTION = {
    "entry": "Buys fresh short-range expansions only when same-day breadth is constructive and not overheated; stock-level confirmation requires an orderly positive close rather than a single-session surge. The market hypothesis requires the complete daily cross-section but no external index feed.",
    "exit": "Exits after twelve signal bars, broad-market breadth deterioration, a ten percent loss from the next-open reference, a twenty percent gain, or a close below the prior twenty-day low.",
    "ranking": "Ranks range acceptance by medium-term momentum, recent close strength, and the stock's same-date cross-sectional score.",
    "data": "Uses daily OHLCV and amount; portfolio state, execution, costs, and NAV remain engine-owned.",
}
STRATEGY_LIMITS = {"max_rolling_window": 60, "max_conditions": 80}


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
