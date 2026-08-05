"""Dual-horizon leadership restart for growth boards."""
from __future__ import annotations

import pandas as pd

from strategies.api import create_template_runtime
from strategy_library.generated import codex_2021_now_breadth_thrust_leaders_3x2 as _breadth
from strategy_library.generated import codex_2021_now_growth_pullback_rebound_3x2 as _market_repair


STRATEGY_META = dict(_market_repair.STRATEGY_META)
STRATEGY_META.update(
    {
        "name": "codex_2021_now_dual_horizon_restart_3x2",
        "hypothesis": (
            "Long-horizon growth-board survivors that reaccelerate across three- and ten-day "
            "windows can begin a new leadership leg during constructive market repair states."
        ),
        "portfolio_num_j": 3,
        "portfolio_num_i": 2,
        "expected_market_regimes": [
            "long-horizon leadership restart",
            "post-base acceleration",
            "constructive market repair",
        ],
        "validation": {
            "train_period": ["2021-01-01", "2024-12-31"],
            "test_period": ["2025-01-01", "2026-07-27"],
            "canonical_engine": "legacy",
            "evidence_role": "same-period strategy research",
        },
    }
)

STRATEGY_SEMANTICS = dict(_market_repair.STRATEGY_SEMANTICS)
STRATEGY_SEMANTICS.update(
    {
        "style": "dual_horizon_leadership_restart",
        "holding_period": "three trading days",
    }
)

STRATEGY_DESCRIPTION = {
    "entry": (
        "Selects liquid moderate leaders with renewed three-day acceleration while ten-, "
        "sixty-, and 120-day structure remains below overextension levels."
    ),
    "exit": "Exits three trading days after the dual-horizon restart signal.",
    "ranking": "Prioritizes same-day leadership after the dual-horizon restart filters.",
}
STRATEGY_LIMITS: dict[str, int] = {}


def build_strategy_signals(
    df: pd.DataFrame,
) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    breadth_buy, _, out = _breadth.build_strategy_signals(df)
    out["ret_3"] = out["close"].pct_change(3)
    dual_restart = (
        out["ret_1"].between(0.020, 0.119)
        & (out["ret_3"] >= 0.030)
        & (out["ret_10"] <= 0.220)
        & (out["volume_ratio"] >= 0.50)
        & ((out["gap_pct"] <= -0.008) | (out["gap_pct"] >= 0.001))
        & (out["amount_base_20"] >= 2500.0)
    )
    buy_cond = (breadth_buy & dual_restart).fillna(False)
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
