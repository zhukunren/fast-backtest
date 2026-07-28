"""Intraday demand persistence after a contained opening repricing."""
from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import create_template_runtime
from strategy_library.generated import codex_2021_now_growth_pullback_rebound_3x2 as _market_repair


STRATEGY_META = {
    "name": "codex_2021_now_intraday_pressure_persistence_3x2",
    "hypothesis": (
        "Growth-board stocks driven mainly by same-session demand rather than an opening gap can "
        "continue when they close near the session high during a constructive market repair."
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
        "intraday accumulation",
        "contained opening repricing",
        "constructive market repair",
    ],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "use_market_features": True,
    "market_rank_specs": [],
    "market_aggregate_specs": [
        {"source_col": "mf_is_up", "output_col": "market_pos_ratio", "agg": "mean"},
        {"source_col": "mf_gap", "output_col": "market_median_gap", "agg": "median"},
        {
            "source_col": "mf_intraday_ret",
            "output_col": "market_median_intraday_ret",
            "agg": "median",
        },
        {"source_col": "mf_ret_20", "output_col": "market_median_ret_20", "agg": "median"},
        {
            "source_col": "mf_close_pos",
            "output_col": "market_median_close_pos",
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

STRATEGY_SEMANTICS = dict(_market_repair.STRATEGY_SEMANTICS)
STRATEGY_SEMANTICS.update(
    {
        "style": "intraday_pressure_persistence",
        "holding_period": "three trading days",
    }
)

STRATEGY_DESCRIPTION = {
    "entry": (
        "Requires a contained opening gap, at least 2.5% open-to-close demand, a high close, "
        "moderate total daily return, liquid turnover, and the market-repair regime."
    ),
    "exit": "Exits three trading days after the pressure signal.",
    "ranking": "Ranks open-to-close price pressure while penalizing reliance on the opening gap.",
}
STRATEGY_LIMITS: dict[str, int] = {}


def build_strategy_signals(
    df: pd.DataFrame,
) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = _market_repair._add_features(df)
    out["candidate_priority"] = out["ret_1"].replace(
        [np.inf, -np.inf], np.nan
    ).fillna(-1.0e9)

    pressure_bar = (
        out["ret_1"].between(0.020, 0.119)
        & out["intraday_ret"].between(0.005, 0.180)
        & out["gap_pct"].between(-0.080, 0.080)
        & (out["close_pos"] >= 0.40)
        & out["ret_20"].between(-0.08, 1.00)
        & (out["close"] >= out["ma20"] * 0.95)
        & out["volume_ratio"].between(0.50, 6.00)
        & (out["amount_base_20"] >= 2500.0)
    )
    buy_cond = (_market_repair._regime_signal(out) & pressure_bar).fillna(False)
    sell_cond = buy_cond.shift(3, fill_value=False).fillna(False)
    return buy_cond, sell_cond, out


def build_market_features_hook(df: pd.DataFrame) -> pd.DataFrame:
    return _market_repair.build_market_features_hook(df)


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
