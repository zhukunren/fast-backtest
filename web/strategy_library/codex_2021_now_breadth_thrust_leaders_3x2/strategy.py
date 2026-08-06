"""Breadth-thrust leaders selected on exceptionally strong market closes."""
from __future__ import annotations

import pandas as pd

from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from strategies.api import BaseStrategy
from strategies.api import compute_feature_batch, compute_signal_batch
from strategies.api import build_board_time_ok as _build_board_time_ok
from strategies.api import build_index_time_ok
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


def _compute_stock_signals(
    df: pd.DataFrame,
) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = _market_repair._add_features(df)
    pos = _market_repair._market_series(out, "market_pos_ratio")
    median_gap = _market_repair._market_series(out, "market_median_gap")
    median_intraday = _market_repair._market_series(out, "market_median_intraday_ret")
    median_20 = _market_repair._market_series(out, "market_median_ret_20")
    median_close_pos = _market_repair._market_series(out, "market_median_close_pos")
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
    selective_stress_thrust = (
        (median_close_pos <= 0.914174)
        & (intraday_ma10_prior <= 0.005265)
        & (median_gap <= 0.008031)
        & (ret20_ma10_prior <= -0.119555)
        & (out["ret_1"] >= 0.060)
        & (out["close_pos"] >= 0.70)
    )
    moderate_leader = (
        out["ret_1"].between(0.020, 0.119)
        & out["ret_20"].between(-0.08, 1.00)
        & (out["close"] >= out["ma20"] * 0.95)
        & out["volume_ratio"].between(0.50, 6.00)
        & (out["amount_base_20"] >= 2500.0)
    )
    buy_cond = (
        ((breadth_thrust | opening_repricing) & moderate_leader)
        | (selective_stress_thrust & moderate_leader)
    ).fillna(False)
    sell_cond = buy_cond.shift(3, fill_value=False).fillna(False)
    return buy_cond, sell_cond, out


def _compute_stock_features(df: pd.DataFrame) -> pd.DataFrame:
    return _market_repair._compute_stock_features(df)


def build_index_timing_signal(index_df: pd.DataFrame) -> pd.Series:
    return pd.Series(True, index=index_df.index, dtype=bool)


def build_board_timing_signal(board_df: pd.DataFrame) -> pd.Series:
    return pd.Series(True, index=board_df.index, dtype=bool)


def build_time_ok(stock_code: str) -> pd.DataFrame:
    return build_index_time_ok(strategy_meta=STRATEGY_META, build_index_timing_signal=build_index_timing_signal, stock_code=stock_code)


def build_board_time_ok(board_code: str) -> pd.DataFrame:
    return _build_board_time_ok(strategy_meta=STRATEGY_META, build_board_timing_signal=build_board_timing_signal, board_code=board_code)


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS
    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(
            panel,
            _compute_stock_features,
            strategy_meta=self.STRATEGY_META,
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_stock_signals)
    build_time_ok = staticmethod(build_time_ok)
    build_board_time_ok = staticmethod(build_board_time_ok)
