"""High-relative-strength range expansion strategy with six slots."""

from __future__ import annotations

from strategies.api import BaseStrategy, build_shared_panel_feature_graph, compute_feature_batch, compute_signal_batch
from strategy_library.generated._codex_2026_family_core import (
    FEATURE_COLUMNS,
    compute_family_features,
    compute_family_signals,
)

FAMILY = "breakout_momentum"
STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "codex_2026_breakout_momentum_6slots",
    "hypothesis": "A tight twenty-day range break with confirmed momentum has better continuation odds when more than 85 percent of the configured universe advances.",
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
    "market_aggregate_specs": [{"source_col": "positive_day", "output_col": "market_positive_fraction", "agg": "mean"}],
    "market_feature_passthrough_cols": [],
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
    "independence": {"signal_family": "breakout_momentum", "research_basis": "raw_market_data"},
    "universe_assumption": {
        "source": "config.backtest",
        "locked": False,
        "notes": "Uses the configured growth-board universe without symbol-specific exclusions.",
    },
    "expected_market_regimes": ["constructive growth trend", "selective high-volatility opportunities"],
}
STRATEGY_SEMANTICS = {
    "style": FAMILY,
    "holding_period": "up to 6 trading days",
    "market": "configured growth-board universe",
    "timeframe": "daily",
}
STRATEGY_DESCRIPTION = {
    "entry": "Buys fresh twenty-day highs after positive five and twenty-day momentum, a firm close, above-average volume, and at least 85 percent of the configured universe advancing.",
    "exit": "Exits after six signal bars, an eight percent loss from the next-open reference, a twelve percent gain, or a close below the ten-day average.",
    "ranking": "Prioritizes the family's momentum score and same-day cross-sectional rank.",
    "data": "Uses daily OHLCV and amount; engine owns next-bar execution, tradability, costs, holdings, and NAV.",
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
