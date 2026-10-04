"""Dual-horizon leadership restart for growth boards."""

from __future__ import annotations

import pandas as pd

from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from strategies.api import (
    BaseStrategy,
    build_index_time_ok,
    build_shared_panel_feature_graph,
    compute_feature_batch,
    compute_signal_batch,
)
from strategies.api import build_board_time_ok as _build_board_time_ok
from strategy_library.generated import codex_2021_now_breadth_thrust_leaders_3x2 as _breadth
from strategy_library.generated import codex_2021_now_growth_pullback_rebound_3x2 as _market_repair
from strategy_library.generated._codex_2021_now_panel_utils import prepare_panel, restore_panel_order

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
STRATEGY_SEMANTICS.update({"style": "dual_horizon_leadership_restart", "holding_period": "three trading days"})

STRATEGY_DESCRIPTION = {
    "entry": (
        "Selects liquid moderate leaders with renewed three-day acceleration while ten-, "
        "sixty-, and 120-day structure remains below overextension levels."
    ),
    "exit": "Exits three trading days after the dual-horizon restart signal.",
    "ranking": "Prioritizes same-day leadership after the dual-horizon restart filters.",
}
STRATEGY_LIMITS: dict[str, int] = {}


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    required = {
        "amount_base_20",
        "close_pos",
        "gap_pct",
        "ma20",
        "market_median_close_pos",
        "market_median_gap",
        "market_median_intraday_ret",
        "market_median_ret_20",
        "market_pos_ratio",
        "ret_1",
        "ret_10",
        "ret_20",
        "volume_ratio",
    }
    missing = sorted(required - set(df.columns), key=str.casefold)
    if missing:
        raise ValueError(f"dual horizon signal stage is missing columns: {missing}")
    out, source_marked_sorted = prepare_panel(df)
    breadth_buy = _breadth.build_breadth_buy_condition(out)
    out["ret_3"] = out["close"].groupby(out["stock_code"], sort=False).pct_change(3)
    dual_restart = (
        out["ret_1"].between(0.020, 0.119)
        & (out["ret_3"] >= 0.030)
        & (out["ret_10"] <= 0.220)
        & (out["volume_ratio"] >= 0.50)
        & ((out["gap_pct"] <= -0.008) | (out["gap_pct"] >= 0.001))
        & (out["amount_base_20"] >= 2500.0)
    )
    buy_cond = (breadth_buy & dual_restart).fillna(False)
    sell_cond = buy_cond.groupby(out["stock_code"], sort=False).shift(3, fill_value=False).fillna(False)
    out["__panel_buy_raw__"] = buy_cond.to_numpy(dtype=bool, copy=False)
    out["__panel_sell_raw__"] = sell_cond.to_numpy(dtype=bool, copy=False)
    result = restore_panel_order(out, source_marked_sorted=source_marked_sorted)
    buy_raw = result.pop("__panel_buy_raw__").astype(bool)
    sell_raw = result.pop("__panel_sell_raw__").astype(bool)
    return buy_raw, sell_raw, result


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    return _market_repair.compute_market_repair_features(df)


def build_index_timing_signal(index_df: pd.DataFrame) -> pd.Series:
    return pd.Series(True, index=index_df.index, dtype=bool)


def build_board_timing_signal(board_df: pd.DataFrame) -> pd.Series:
    return pd.Series(True, index=board_df.index, dtype=bool)


def build_time_ok(stock_code: str) -> pd.DataFrame:
    return build_index_time_ok(
        strategy_meta=STRATEGY_META, build_index_timing_signal=build_index_timing_signal, stock_code=stock_code
    )


def build_board_time_ok(board_code: str) -> pd.DataFrame:
    return _build_board_time_ok(
        strategy_meta=STRATEGY_META, build_board_timing_signal=build_board_timing_signal, board_code=board_code
    )


class Strategy(BaseStrategy):
    USE_SHARED_FEATURE_PLAN = True
    USE_SHARED_FEATURE_PLAN = True
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)

    build_time_ok = staticmethod(build_time_ok)
    build_board_time_ok = staticmethod(build_board_time_ok)


FEATURE_GRAPH = build_shared_panel_feature_graph(
    Strategy,
    graph_id="strategy_library.generated.codex_2021_now_dual_horizon_restart_3x2",
    input_names=("open", "high", "low", "close", "volume", "amount"),
    output_names=(
        "ret_1",
        "ret_5",
        "ret_10",
        "ret_20",
        "ret_60",
        "ret_120",
        "ma5",
        "ma10",
        "ma20",
        "amount_base_20",
        "volume_base_20",
        "volume_ratio",
        "ma5_10",
        "gap_pct",
        "intraday_ret",
        "close_pos",
        "candidate_priority",
        "mf_is_up",
        "mf_gap",
        "mf_intraday_ret",
        "mf_ret_20",
        "mf_close_pos",
    ),
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH
FEATURE_GRAPH = build_shared_panel_feature_graph(
    Strategy,
    graph_id="strategy_library.generated.codex_2021_now_dual_horizon_restart_3x2",
    input_names=("open", "high", "low", "close", "volume", "amount"),
    output_names=(
        "ret_1",
        "ret_5",
        "ret_10",
        "ret_20",
        "ret_60",
        "ret_120",
        "ma5",
        "ma10",
        "ma20",
        "amount_base_20",
        "volume_base_20",
        "volume_ratio",
        "ma5_10",
        "gap_pct",
        "intraday_ret",
        "close_pos",
        "candidate_priority",
        "mf_is_up",
        "mf_gap",
        "mf_intraday_ret",
        "mf_ret_20",
        "mf_close_pos",
    ),
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH
