from __future__ import annotations

import pandas as pd

from strategies.templates.runtime import create_template_runtime
from strategy_library.generated._codex_2021_now_research_kernel import StrategyParams, entry_exit, market_features, signal_frame

PARAMS = StrategyParams("downside_resilient", 18.0, 0.036, 0.40, 0.012, 0.15, -0.070, -0.140, 5, 0.010, 0.052, 0.050, 0.962, 3000.0, 0.000, 0.145, 0.020, 0.620, -0.050, 0.220, 3.20, 0.50, 0.60, 0.34, 4)
STRATEGY_META = {
    "name": "codex_2021_now_downside_resilient_rotation_3x2",
    "hypothesis": "Stocks with positive momentum but shallow 60-day drawdown should compound better through mixed regimes than high-beta chases.",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "price_columns": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "universe_assumption": {"source": "runtime_growth_prefixes", "locked": False, "notes": "Growth prefixes; historical ST and delisting data incomplete."},
    "validation": {"train_period": ["2021-01-04", "2024-12-31"], "test_period": ["2025-01-01", "2026-07-22"]},
    "expected_market_regimes": ["mixed", "post_drawdown_repair", "low_volatility_trend"],
    "sort_spec": ["+candidate_rank", "-factor_value"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "use_market_features": True,
    "market_rank_specs": [{"feature_col": "mf_candidate_score", "rank_col": "candidate_rank", "pct_col": "candidate_pct_rank", "count_col": "candidate_rank_count", "ascending": False}],
    "market_aggregate_specs": [{"source_col": "mf_growth_is_up", "output_col": "market_pos_ratio", "agg": "mean"}, {"source_col": "mf_growth_is_strong", "output_col": "market_strong_ratio", "agg": "mean"}, {"source_col": "mf_growth_is_limit_like", "output_col": "market_limit_ratio", "agg": "mean"}, {"source_col": "mf_growth_ret_5", "output_col": "market_median_ret_5", "agg": "median"}, {"source_col": "mf_growth_ret_20", "output_col": "market_median_ret_20", "agg": "median"}],
    "market_feature_passthrough_cols": [],
    "use_index_timing": False,
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "risk_control": {"enable_nv": False, "enable_dd": False, "warn_dd": -0.075, "danger_dd": -0.140, "lock_dd": -0.215, "dd_ratios": [1.0, 0.70, 0.34, 0.0]},
}
STRATEGY_SEMANTICS = {"strategy_type": "factor", "holding_period": "short", "market": "A_share_growth", "timeframe": "daily", "primary_signals": ["downside_resilience", "low_drawdown"], "risk_profile": "drawdown_scaled"}
STRATEGY_DESCRIPTION = {"entry": "Buys shallow-drawdown momentum names when breadth is stable.", "exit": "Short profit/time/stops.", "ranking": "Ranks downside-resilient momentum.", "market_features": "Framework rank and breadth.", "risk": "Engine drawdown scaling.", "data_assumptions": "OHLCV and amount only."}
STRATEGY_LIMITS = {}


def factor_engine(df: pd.DataFrame) -> pd.DataFrame:
    return signal_frame(df, PARAMS)


def factor_entry_exit_rules(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    return entry_exit(df, PARAMS)


def build_strategy_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = factor_engine(df)
    buy_cond, sell_cond = factor_entry_exit_rules(out)
    return buy_cond, sell_cond, out


def build_market_features_hook(df: pd.DataFrame) -> pd.DataFrame:
    return market_features(df, PARAMS)


def build_index_timing_signal(index_df: pd.DataFrame) -> pd.Series:
    return pd.Series(True, index=index_df.index, dtype=bool)


def build_board_timing_signal(board_df: pd.DataFrame) -> pd.Series:
    return pd.Series(True, index=board_df.index, dtype=bool)


_RUNTIME = create_template_runtime(strategy_meta=STRATEGY_META, build_strategy_signals=build_strategy_signals, build_market_features_hook=build_market_features_hook, build_index_timing_signal=build_index_timing_signal, build_board_timing_signal=build_board_timing_signal)


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    return _RUNTIME.trade_function(df)


def build_market_features(df: pd.DataFrame) -> pd.DataFrame:
    return _RUNTIME.build_market_features(df)


def build_time_ok(stock_code: str) -> pd.DataFrame:
    return _RUNTIME.build_time_ok(stock_code)


def build_board_time_ok(board_code: str) -> pd.DataFrame:
    return _RUNTIME.build_board_time_ok(board_code)


Strategy = _RUNTIME.create_strategy_class(trade_function=trade_function, strategy_semantics=STRATEGY_SEMANTICS, strategy_description=STRATEGY_DESCRIPTION, strategy_limits=STRATEGY_LIMITS, build_market_features=build_market_features, build_time_ok=build_time_ok, build_board_time_ok=build_board_time_ok)
