"""Breakout from a controlled twenty-day growth-board range."""

from __future__ import annotations

import numpy as np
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
from strategy_library.generated import codex_2021_now_growth_pullback_rebound_3x2 as _market_repair
from strategy_library.generated._codex_2021_now_panel_utils import prepare_panel, restore_panel_order

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "name": "codex_2021_now_dormant_range_breakout_3x2",
    "hypothesis": (
        "A liquid growth stock emerging near its prior twenty-day high after controlled range "
        "volatility can sustain repricing when the broader market is repairing."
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
    "expected_market_regimes": ["range compression", "fresh price discovery", "constructive market repair"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "use_market_features": True,
    "market_rank_specs": [],
    "market_aggregate_specs": [
        {"source_col": "mf_is_up", "output_col": "market_pos_ratio", "agg": "mean"},
        {"source_col": "mf_gap", "output_col": "market_median_gap", "agg": "median"},
        {"source_col": "mf_intraday_ret", "output_col": "market_median_intraday_ret", "agg": "median"},
        {"source_col": "mf_ret_20", "output_col": "market_median_ret_20", "agg": "median"},
        {"source_col": "mf_close_pos", "output_col": "market_median_close_pos", "agg": "median"},
    ],
    "market_feature_passthrough_cols": [],
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = dict(_market_repair.STRATEGY_SEMANTICS)
STRATEGY_SEMANTICS.update({"style": "dormant_range_breakout", "holding_period": "three trading days"})

STRATEGY_DESCRIPTION = {
    "entry": (
        "Requires controlled pre-breakout dispersion, a close near the prior twenty-day high, "
        "positive expansion with usable volume, liquidity, and a constructive market state."
    ),
    "exit": "Exits three trading days after the breakout signal.",
    "ranking": "Ranks breakout bars by same-day expansion strength.",
}
STRATEGY_LIMITS: dict[str, int] = {}


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    required = {
        "amount_base_20",
        "close_pos",
        "intraday_ret",
        "ma20",
        "market_median_close_pos",
        "market_median_gap",
        "market_median_intraday_ret",
        "market_median_ret_20",
        "market_pos_ratio",
        "ret_1",
        "ret_20",
        "volume_ratio",
    }
    missing = sorted(required - set(df.columns), key=str.casefold)
    if missing:
        raise ValueError(f"dormant range signal stage is missing columns: {missing}")
    out, source_marked_sorted = prepare_panel(df)
    codes = out["stock_code"]
    prior_high20 = (
        out["high"]
        .groupby(codes, sort=False)
        .shift(1)
        .groupby(codes, sort=False)
        .rolling(20, min_periods=20)
        .max()
        .reset_index(level=0, drop=True)
    )
    prior_low20 = (
        out["low"]
        .groupby(codes, sort=False)
        .shift(1)
        .groupby(codes, sort=False)
        .rolling(20, min_periods=20)
        .min()
        .reset_index(level=0, drop=True)
    )
    out["range_width20"] = prior_high20 / prior_low20.replace(0.0, np.nan) - 1.0
    out["realized_vol10"] = (
        out["ret_1"]
        .groupby(codes, sort=False)
        .shift(1)
        .groupby(codes, sort=False)
        .rolling(10, min_periods=10)
        .std()
        .reset_index(level=0, drop=True)
    )
    out["breakout_distance"] = out["close"] / prior_high20.replace(0.0, np.nan) - 1.0
    out["candidate_priority"] = out["ret_1"].replace([np.inf, -np.inf], np.nan).fillna(-1.0e9)

    controlled_breakout = (
        out["ret_1"].between(0.020, 0.119)
        & (out["breakout_distance"] >= -0.080)
        & (out["range_width20"] <= 1.200)
        & (out["realized_vol10"] <= 0.120)
        & (out["close_pos"] >= 0.35)
        & out["ret_20"].between(-0.08, 1.00)
        & (out["close"] >= out["ma20"] * 0.95)
        & out["volume_ratio"].between(0.45, 6.00)
        & (out["amount_base_20"] >= 2500.0)
    )
    buy_cond = (_market_repair.build_market_repair_regime_signal(out) & controlled_breakout).fillna(False)
    sell_cond = buy_cond.groupby(codes, sort=False).shift(3, fill_value=False).fillna(False)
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
    graph_id="strategy_library.generated.codex_2021_now_dormant_range_breakout_3x2",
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
    graph_id="strategy_library.generated.codex_2021_now_dormant_range_breakout_3x2",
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
