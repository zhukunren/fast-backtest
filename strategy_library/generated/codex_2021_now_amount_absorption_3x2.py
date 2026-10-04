from __future__ import annotations

import pandas as pd

from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from strategies.api import BaseStrategy, build_shared_panel_feature_graph, compute_feature_batch, compute_signal_batch
from strategy_library.generated._codex_2021_now_acceptance_kernel import (
    AcceptanceParams,
    compute_raw_signals_for_params,
)
from strategy_library.generated.codex_2024_now_ret400_win55_2x2 import compute_acceptance_features

PARAMS = AcceptanceParams(
    style="amount_absorption",
    name="codex_2021_now_amount_absorption_3x2",
    hypothesis=(
        "Growth-board leaders with expanding traded amount, a high close location, and broad-tape "
        "confirmation reflect demand absorption that can persist beyond the signal close."
    ),
    market_pos_min=0.580,
    market_ret20_min=-0.040,
    market_ret20_max=0.100,
    ret1_min=0.120,
    ret1_max=0.185,
    ret3_min=0.125,
    ret5_min=0.165,
    ret5_max=0.560,
    ret20_min=0.020,
    close_pos_min=0.735,
    body_pct_min=0.240,
    upper_shadow_max=0.270,
    vol_ratio_min=1.180,
    vol_ratio_max=4.200,
    amount_ratio_min=1.700,
    amount_ma20_min=3500.0,
    accept_rank_max=24.0,
    cooldown_days=2,
    take_profit_ret2=0.026,
    take_profit_ret3=0.058,
    score_ret5_weight=4.0,
    score_amount_weight=-0.05,
)


STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "name": "codex_2021_now_amount_absorption_3x2",
    "hypothesis": (
        "Growth-board leaders with expanding traded amount, a high close location, and broad-tape "
        "confirmation reflect demand absorption that can persist beyond the signal close."
    ),
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "price_columns": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "universe_assumption": {
        "source": "config.backtest",
        "locked": True,
        "prefixes": ["300", "301", "688"],
        "filters": {"exclude_bj": True, "exclude_st": True},
    },
    "validation": {
        "train_period": ["2021-01-01", "2024-12-31"],
        "test_period": ["2025-01-01", "2026-07-27"],
        "canonical_engine": "legacy",
        "evidence_role": "same-period strategy research",
    },
    "expected_market_regimes": [
        "broad growth-board impulse days",
        "moderate risk-on rebounds after consolidation",
        "short holding windows with next-bar liquidity",
    ],
    "sort_spec": ["-score"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "use_market_features": True,
    "market_rank_specs": [
        {
            "feature_col": "mf_acceptance_score",
            "rank_col": "accept_rank",
            "pct_col": "accept_pct_rank",
            "count_col": "accept_rank_count",
            "ascending": False,
        }
    ],
    "market_aggregate_specs": [
        {"source_col": "mf_growth_is_up", "output_col": "market_pos_ratio", "agg": "mean"},
        {"source_col": "mf_growth_is_strong", "output_col": "market_strong_ratio", "agg": "mean"},
        {"source_col": "mf_growth_is_limit_like", "output_col": "market_limit_ratio", "agg": "mean"},
        {"source_col": "mf_growth_ret_5", "output_col": "market_median_ret_5", "agg": "median"},
        {"source_col": "mf_growth_ret_20", "output_col": "market_median_ret_20", "agg": "median"},
    ],
    "market_feature_passthrough_cols": [],
    "use_index_timing": False,
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {
    "style": "amount_absorption",
    "holding_period": "1-5 trading days",
    "market": "A-share growth boards",
    "timeframe": "daily",
    "core_signal": "amount expansion and close acceptance confirmed by growth-board breadth",
}

STRATEGY_DESCRIPTION = {
    "entry": STRATEGY_META["hypothesis"],
    "exit": "Five-day time exit, ret2/ret3 profit exit, and failed-acceptance stop.",
    "ranking": "Cross-sectional acceptance score with an amount-absorption quality adjustment.",
    "data": "Uses OHLCV and amount only; market breadth and ranks are computed from the daily panel.",
}
STRATEGY_LIMITS = {"max_rolling_window": 60, "max_conditions": 80}


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    return compute_raw_signals_for_params(df, PARAMS)


class Strategy(BaseStrategy):
    USE_SHARED_FEATURE_PLAN = True
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, compute_acceptance_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)


FEATURE_GRAPH = build_shared_panel_feature_graph(
    Strategy,
    graph_id="strategy_library.generated.codex_2021_now_amount_absorption_3x2",
    input_names=("open", "high", "low", "close", "volume", "amount"),
    output_names=(
        "ret_1",
        "ret_2",
        "ret_3",
        "ret_5",
        "ret_10",
        "ret_20",
        "prev_ret_1",
        "ma5",
        "ma10",
        "ma20",
        "ma60",
        "vol_ma20",
        "amount_ma20",
        "vol_ratio",
        "amount_ratio",
        "ma20_slope5",
        "range_pct",
        "close_pos",
        "body_pct",
        "upper_shadow_pct",
        "gap_pct",
        "intraday_ret",
        "mf_acceptance_score",
        "mf_growth_is_up",
        "mf_growth_is_strong",
        "mf_growth_is_limit_like",
        "mf_growth_ret_5",
        "mf_growth_ret_20",
    ),
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH
