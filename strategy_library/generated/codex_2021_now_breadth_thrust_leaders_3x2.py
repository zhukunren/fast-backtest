"""Breadth-thrust leaders selected on exceptionally strong market closes."""
from __future__ import annotations
from strategies.api import build_shared_panel_feature_graph

import pandas as pd

from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from strategies.api import BaseStrategy
from strategies.api import compute_feature_batch, compute_signal_batch
from strategy_library.generated._codex_2021_now_panel_utils import (
    date_level_frame,
    prepare_panel,
    restore_panel_order,
)
from strategy_library.generated import codex_2021_now_growth_pullback_rebound_3x2 as _market_repair


STRATEGY_META = dict(_market_repair.STRATEGY_META)
STRATEGY_META.update(
    {
        "name": "codex_2021_now_breadth_thrust_leaders_3x2",
        "hypothesis": (
            "Moderate growth-board leaders can continue when the cross-sectional market "
            "finishes at an exceptionally high location within the daily range."
        ),
        "portfolio_num_j": 3,
        "portfolio_num_i": 2,
        "expected_market_regimes": [
            "broad strong-close thrust",
            "synchronized demand expansion",
            "growth-board leadership rotation",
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
        "style": "breadth_thrust_moderate_leaders",
        "holding_period": "three trading days",
    }
)

STRATEGY_DESCRIPTION = {
    "entry": (
        "Selects liquid 2%-11.9% growth-board leaders when the market either closes "
        "exceptionally high or confirms a broad positive opening repricing."
    ),
    "exit": "Exits three trading days after the breadth-thrust signal.",
    "ranking": "Prioritizes the strongest moderate leader return on each thrust day.",
}
STRATEGY_LIMITS: dict[str, int] = {}


def build_breadth_buy_condition(out: pd.DataFrame) -> pd.Series:
    dates = date_level_frame(
        out,
        (
            "market_pos_ratio",
            "market_median_gap",
            "market_median_intraday_ret",
            "market_median_ret_20",
            "market_median_close_pos",
        ),
    )
    pos = pd.to_numeric(dates["market_pos_ratio"], errors="coerce")
    median_gap = pd.to_numeric(dates["market_median_gap"], errors="coerce")
    median_intraday = pd.to_numeric(dates["market_median_intraday_ret"], errors="coerce")
    median_20 = pd.to_numeric(dates["market_median_ret_20"], errors="coerce")
    median_close_pos = pd.to_numeric(dates["market_median_close_pos"], errors="coerce")
    intraday_ma10_prior = median_intraday.shift(1).rolling(10, min_periods=10).mean()
    pos_ma10_prior = pos.shift(1).rolling(10, min_periods=10).mean()
    ret20_ma10_prior = median_20.shift(1).rolling(10, min_periods=10).mean()
    breadth_thrust = median_close_pos > 0.914174
    opening_repricing = (
        (median_close_pos <= 0.914174)
        & (intraday_ma10_prior <= 0.005265)
        & (median_gap > 0.008031)
        & (pos_ma10_prior > 0.463505)
    )
    selective_stress_market = (
        (median_close_pos <= 0.914174)
        & (intraday_ma10_prior <= 0.005265)
        & (median_gap <= 0.008031)
        & (ret20_ma10_prior <= -0.119555)
    )
    moderate_leader = (
        out["ret_1"].between(0.020, 0.119)
        & out["ret_20"].between(-0.08, 1.00)
        & (out["close"] >= out["ma20"] * 0.95)
        & out["volume_ratio"].between(0.50, 6.00)
        & (out["amount_base_20"] >= 2500.0)
    )
    regular_market = pd.Series(
        (breadth_thrust | opening_repricing).to_numpy(dtype=bool),
        index=dates["trade_date"],
    )
    stress_market = pd.Series(
        selective_stress_market.to_numpy(dtype=bool),
        index=dates["trade_date"],
    )
    regular = out["trade_date"].map(regular_market).fillna(False)
    stress = (
        out["trade_date"].map(stress_market).fillna(False)
        & (out["ret_1"] >= 0.060)
        & (out["close_pos"] >= 0.70)
    )
    return ((regular | stress) & moderate_leader).fillna(False)


def _compute_panel_features(panel: pd.DataFrame) -> pd.DataFrame:
    return _market_repair.compute_market_repair_features(panel)


def _compute_panel_signals(
    panel: pd.DataFrame,
) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    required = {
        "amount_base_20",
        "close_pos",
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
    missing = sorted(required - set(panel.columns), key=str.casefold)
    if missing:
        raise ValueError(f"breadth thrust signal stage is missing columns: {missing}")
    out, source_marked_sorted = prepare_panel(panel)
    buy_cond = build_breadth_buy_condition(out).fillna(False)
    sell_cond = buy_cond.groupby(out["stock_code"], sort=False).shift(3, fill_value=False)
    out["__panel_buy_raw__"] = buy_cond.to_numpy(dtype=bool, copy=False)
    out["__panel_sell_raw__"] = sell_cond.fillna(False).to_numpy(
        dtype=bool,
        copy=False,
    )
    result = restore_panel_order(out, source_marked_sorted=source_marked_sorted)
    buy_raw = result.pop("__panel_buy_raw__").astype(bool)
    sell_raw = result.pop("__panel_sell_raw__").astype(bool)
    return buy_raw, sell_raw, result


class Strategy(BaseStrategy):
    USE_SHARED_FEATURE_PLAN = True
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS
    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(
            panel,
            _compute_panel_features,
            strategy_meta=self.STRATEGY_META,
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)


__all__ = ["Strategy", "build_breadth_buy_condition"]

FEATURE_GRAPH = build_shared_panel_feature_graph(
    Strategy,
    graph_id="strategy_library.generated.codex_2021_now_breadth_thrust_leaders_3x2",
    input_names=("open", "high", "low", "close", "volume", "amount",),
    output_names=("ret_1", "ret_5", "ret_10", "ret_20", "ret_60", "ret_120", "ma5", "ma10", "ma20", "amount_base_20", "volume_base_20", "volume_ratio", "ma5_10", "gap_pct", "intraday_ret", "close_pos", "candidate_priority", "mf_is_up", "mf_gap", "mf_intraday_ret", "mf_ret_20", "mf_close_pos",),
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH
