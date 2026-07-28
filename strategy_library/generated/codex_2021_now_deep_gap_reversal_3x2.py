"""Deep opening-gap reversal during forced-selling market states."""
from __future__ import annotations

import pandas as pd

from strategies.api import create_template_runtime
from strategy_library.generated import codex_2021_now_opening_gap_rejection_3x2 as _gap_rejection


STRATEGY_META = {
    "name": "codex_2021_now_deep_gap_reversal_3x2",
    "hypothesis": (
        "A 3%-8.5% opening gap-down that is forcefully rejected can produce a multi-day rebound "
        "when broad liquidity or turbulent oversold conditions indicate forced selling."
    ),
    "required_fields": [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
    ],
    "price_columns": [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
    ],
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
        "forced-selling liquidation",
        "deep opening dislocation",
        "oversold liquidity repair",
    ],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "use_market_features": True,
    "market_rank_specs": [],
    "market_aggregate_specs": [
        {
            "source_col": "mf_volume_ratio",
            "output_col": "market_median_volume_ratio",
            "agg": "median",
        },
        {
            "source_col": "mf_ret_20",
            "output_col": "market_median_ret_20",
            "agg": "median",
        },
        {
            "source_col": "mf_ret_1",
            "output_col": "market_ret_1_std",
            "agg": "std",
        },
        {
            "source_col": "mf_is_limit_like",
            "output_col": "market_limit_ratio",
            "agg": "mean",
        },
        {
            "source_col": "mf_gap",
            "output_col": "market_median_gap",
            "agg": "median",
        },
        {
            "source_col": "mf_close_pos",
            "output_col": "market_median_close_pos",
            "agg": "median",
        },
        {
            "source_col": "mf_ret_5",
            "output_col": "market_median_ret_5",
            "agg": "median",
        },
    ],
    "market_feature_passthrough_cols": [],
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = dict(_gap_rejection.STRATEGY_SEMANTICS)
STRATEGY_SEMANTICS.update(
    {
        "style": "deep_opening_gap_reversal",
        "holding_period": "five trading days",
    }
)

STRATEGY_DESCRIPTION = {
    "entry": (
        "Selects liquid stocks opening 3%-8.5% below the prior close that recover at least 3% "
        "intraday, reclaim the upper session range, and occur in a forced-selling regime."
    ),
    "exit": "Exits five trading days after the deep-gap reversal signal.",
    "ranking": "Prioritizes stronger intraday repair, deeper rejected gaps, and high closes.",
}
STRATEGY_LIMITS: dict[str, int] = {}


def build_strategy_signals(
    df: pd.DataFrame,
) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = _gap_rejection._add_features(df)
    deep_reversal = (
        out["gap_pct"].between(-0.085, -0.030)
        & (out["intraday_ret"] >= 0.030)
        & out["ret_1"].between(-0.055, 0.019)
        & (out["close_pos"] >= 0.62)
        & (out["lower_shadow_pct"] >= 0.08)
        & out["ret_20"].between(-0.18, 0.65)
        & out["volume_ratio"].between(0.35, 4.50)
        & (out["amount_base_20"] >= 2500.0)
    )
    buy_cond = (_gap_rejection._regime_signal(out) & deep_reversal).fillna(False)
    sell_cond = buy_cond.shift(5, fill_value=False).fillna(False)
    return buy_cond, sell_cond, out


def build_market_features_hook(df: pd.DataFrame) -> pd.DataFrame:
    return _gap_rejection.build_market_features_hook(df)


def build_index_timing_signal(index_df: pd.DataFrame) -> pd.Series:
    return pd.Series(True, index=index_df.index, dtype=bool)


def build_board_timing_signal(board_df: pd.DataFrame) -> pd.Series:
    return pd.Series(True, index=board_df.index, dtype=bool)


_RUNTIME = create_template_runtime(
    strategy_meta=STRATEGY_META,
    build_strategy_signals=build_strategy_signals,
    build_market_features_hook=build_market_features_hook,
    build_index_timing_signal=build_index_timing_signal,
    build_board_timing_signal=build_board_timing_signal,
)


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    return _RUNTIME.trade_function(df.copy())


def build_market_features(df: pd.DataFrame) -> pd.DataFrame:
    return _RUNTIME.build_market_features(df)


def build_time_ok(stock_code: str) -> pd.DataFrame:
    return _RUNTIME.build_time_ok(stock_code)


def build_board_time_ok(board_code: str) -> pd.DataFrame:
    return _RUNTIME.build_board_time_ok(board_code)


Strategy = _RUNTIME.create_strategy_class(
    trade_function=trade_function,
    strategy_semantics=STRATEGY_SEMANTICS,
    strategy_description=STRATEGY_DESCRIPTION,
    strategy_limits=STRATEGY_LIMITS,
    build_market_features=build_market_features,
    build_time_ok=build_time_ok,
    build_board_time_ok=build_board_time_ok,
)
