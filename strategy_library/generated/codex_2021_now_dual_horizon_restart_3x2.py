"""Dual-horizon leadership restart for growth boards."""
from __future__ import annotations

import pandas as pd

from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from strategies.api import BaseStrategy
from strategies.api import compute_feature_batch, compute_signal_batch
from strategies.api import build_board_time_ok as _build_board_time_ok
from strategies.api import build_index_time_ok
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


def _compute_panel_signals(
    df: pd.DataFrame,
) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    breadth_buy, _, out = _breadth._compute_panel_signals(df)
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
    return buy_cond, sell_cond, out


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    return _market_repair._compute_panel_features(df)


def build_index_timing_signal(index_df: pd.DataFrame) -> pd.Series:
    return pd.Series(True, index=index_df.index, dtype=bool)


def build_board_timing_signal(board_df: pd.DataFrame) -> pd.Series:
    return pd.Series(True, index=board_df.index, dtype=bool)


def build_time_ok(stock_code: str) -> pd.DataFrame:
    return build_index_time_ok(
        strategy_meta=STRATEGY_META,
        build_index_timing_signal=build_index_timing_signal,
        stock_code=stock_code,
    )


def build_board_time_ok(board_code: str) -> pd.DataFrame:
    return _build_board_time_ok(
        strategy_meta=STRATEGY_META,
        build_board_timing_signal=build_board_timing_signal,
        board_code=board_code,
    )


class Strategy(BaseStrategy):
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
    build_time_ok = staticmethod(build_time_ok)
    build_board_time_ok = staticmethod(build_board_time_ok)
