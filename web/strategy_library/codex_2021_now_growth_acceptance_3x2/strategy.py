"""Gap-rejection strategy for liquid STAR Market and ChiNext names."""
from __future__ import annotations

import pandas as pd

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    SignalBatch,
    build_board_time_ok as _build_board_time_ok,
    build_index_time_ok,
    compute_feature_batch,
    compute_signal_batch,
)
from strategy_library.generated import (
    codex_2021_now_opening_gap_rejection_3x2 as _opening_gap,
)
from strategy_library.generated._codex_2021_now_panel_utils import (
    prepare_panel,
    restore_panel_order,
)


STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "name": "codex_2021_now_growth_acceptance_3x2",
    "hypothesis": (
        "Liquid growth-board names that reject a meaningful opening gap-down while finishing near "
        "the session high can mean-revert over several days when market turbulence confirms forced selling."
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
        "test_period": ["2025-01-01", "2026-07-22"],
        "diagnostic_window": "2021-01-04 through 2026-07-22 on local stock_daily.parquet",
        "canonical_engine": "legacy",
        "evidence_role": "reusable_diagnostic_not_sealed_oos",
    },
    "expected_market_regimes": [
        "broad volume expansion",
        "forced-selling gap rejection",
        "oversold high-volatility stabilization",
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

STRATEGY_SEMANTICS = {
    "strategy_type": "rule",
    "market": "A_share_growth_boards",
    "timeframe": "daily",
    "style": "growth_board_opening_gap_rejection",
    "holding_period": "five trading days",
    "core_signal": "opening gap rejection with intraday repair and market turbulence confirmation",
}

STRATEGY_DESCRIPTION = {
    "entry": (
        "Selects liquid STAR Market and ChiNext names that gap down 1%-8.5%, repair at least 2.5% "
        "intraday, and close near the session high inside a confirmed market regime."
    ),
    "exit": "Exits five trading days after the gap-rejection signal.",
    "ranking": (
        "Prioritizes intraday repair, rejected gap depth, close location, and medium-horizon context."
    ),
}
STRATEGY_LIMITS = {}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    return _opening_gap.compute_opening_gap_features(df)


def _compute_panel_signals(
    df: pd.DataFrame,
) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    required = {
        "amount_base_20",
        "candidate_priority",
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
        raise ValueError(f"growth acceptance signal stage is missing columns: {missing}")
    out, source_marked_sorted = prepare_panel(df)
    gap_rejection = (
        out["gap_pct"].between(-0.085, -0.010)
        & (out["intraday_ret"] >= 0.025)
        & out["ret_1"].between(-0.055, 0.019)
        & (out["close_pos"] >= 0.62)
        & (out["lower_shadow_pct"] >= 0.08)
        & out["ret_20"].between(-0.18, 0.65)
        & out["volume_ratio"].between(0.35, 4.50)
        & (out["amount_base_20"] >= 2500.0)
    )
    buy_cond = (_opening_gap.build_opening_gap_regime_signal(out) & gap_rejection).fillna(False)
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
