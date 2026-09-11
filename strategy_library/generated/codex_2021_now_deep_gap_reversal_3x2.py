"""Deep opening-gap reversal during forced-selling market states."""
from __future__ import annotations
from strategies.api import build_shared_panel_feature_graph

import pandas as pd

from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from strategies.api import BaseStrategy
from strategies.api import compute_feature_batch, compute_signal_batch
from strategies.api import build_board_time_ok as _build_board_time_ok
from strategies.api import build_index_time_ok
from strategy_library.generated import codex_2021_now_opening_gap_rejection_3x2 as _gap_rejection
from strategy_library.generated._codex_2021_now_panel_utils import (
    prepare_panel,
    restore_panel_order,
)


STRATEGY_META = {
    "strategy_contract_version": "2.0",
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


def _build_rounded_opening_gap_regime_signal(out: pd.DataFrame) -> pd.Series:
    """Use readable thresholds while preserving the original market-state logic."""
    median_volume = pd.to_numeric(
        out.get("market_median_volume_ratio", pd.Series(float("nan"), index=out.index)),
        errors="coerce",
    )
    median_ret_20 = pd.to_numeric(
        out.get("market_median_ret_20", pd.Series(float("nan"), index=out.index)),
        errors="coerce",
    )
    ret_1_std = pd.to_numeric(
        out.get("market_ret_1_std", pd.Series(float("nan"), index=out.index)),
        errors="coerce",
    )
    limit_ratio = pd.to_numeric(
        out.get("market_limit_ratio", pd.Series(float("nan"), index=out.index)),
        errors="coerce",
    )
    median_gap = pd.to_numeric(
        out.get("market_median_gap", pd.Series(float("nan"), index=out.index)),
        errors="coerce",
    )
    median_close_pos = pd.to_numeric(
        out.get("market_median_close_pos", pd.Series(float("nan"), index=out.index)),
        errors="coerce",
    )
    median_ret_5 = pd.to_numeric(
        out.get("market_median_ret_5", pd.Series(float("nan"), index=out.index)),
        errors="coerce",
    )

    limit_ma20_prior = limit_ratio.shift(1).rolling(20, min_periods=20).mean()
    ret20_ma20_prior = median_ret_20.shift(1).rolling(20, min_periods=20).mean()
    volatility_ma5_prior = ret_1_std.shift(1).rolling(5, min_periods=5).mean()
    ret20_ma3_prior = median_ret_20.shift(1).rolling(3, min_periods=3).mean()
    close_pos_ma10_prior = median_close_pos.shift(1).rolling(10, min_periods=10).mean()
    gap_ma20_prior = median_gap.shift(1).rolling(20, min_periods=20).mean()

    active_volume = median_volume > 1.40
    limit_cycle = (median_volume <= 1.40) & (limit_ma20_prior > 0.04)
    turbulent_base = (
        (median_volume <= 1.40)
        & (limit_ma20_prior <= 0.04)
        & (ret20_ma20_prior <= 0.10)
        & (volatility_ma5_prior > 0.03)
    )
    turbulent_reversal = turbulent_base & (
        (ret20_ma3_prior <= -0.12)
        | (
            (ret20_ma3_prior > -0.12)
            & (
                (
                    (close_pos_ma10_prior <= 0.52)
                    & (gap_ma20_prior > 0.00)
                )
                | (
                    (close_pos_ma10_prior > 0.52)
                    & (median_ret_5 <= 0.02)
                )
            )
        )
    )
    return (active_volume | limit_cycle | turbulent_reversal).fillna(False)


def _compute_panel_signals(
    df: pd.DataFrame,
) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    required = {
        "amount_base_20",
        "close_pos",
        "gap_pct",
        "intraday_ret",
        "lower_shadow_pct",
        "market_limit_ratio",
        "market_median_close_pos",
        "market_median_gap",
        "market_median_ret_20",
        "market_median_ret_5",
        "market_median_volume_ratio",
        "market_ret_1_std",
        "ret_1",
        "ret_20",
        "volume_ratio",
    }
    missing = sorted(required - set(df.columns), key=str.casefold)
    if missing:
        raise ValueError(f"deep gap signal stage is missing columns: {missing}")
    out, source_marked_sorted = prepare_panel(df)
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
    buy_cond = (
        _build_rounded_opening_gap_regime_signal(out) & deep_reversal
    ).fillna(False)
    sell_cond = (
        buy_cond.groupby(out["stock_code"], sort=False)
        .shift(5, fill_value=False)
        .fillna(False)
    )
    out["__panel_buy_raw__"] = buy_cond.to_numpy(dtype=bool, copy=False)
    out["__panel_sell_raw__"] = sell_cond.to_numpy(dtype=bool, copy=False)
    result = restore_panel_order(out, source_marked_sorted=source_marked_sorted)
    buy_raw = result.pop("__panel_buy_raw__").astype(bool)
    sell_raw = result.pop("__panel_sell_raw__").astype(bool)
    return buy_raw, sell_raw, result


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    return _gap_rejection.compute_opening_gap_features(df)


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
    build_time_ok = staticmethod(build_time_ok)
    build_board_time_ok = staticmethod(build_board_time_ok)

FEATURE_GRAPH = build_shared_panel_feature_graph(
    Strategy,
    graph_id="strategy_library.generated.codex_2021_now_deep_gap_reversal_3x2",
    input_names=("open", "high", "low", "close", "volume", "amount",),
    output_names=("ret_1", "ret_5", "ret_20", "gap_pct", "intraday_ret", "close_pos", "lower_shadow_pct", "volume_base_20", "amount_base_20", "volume_ratio", "candidate_priority", "mf_volume_ratio", "mf_ret_20", "mf_ret_1", "mf_is_limit_like", "mf_gap", "mf_close_pos", "mf_ret_5",),
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH
