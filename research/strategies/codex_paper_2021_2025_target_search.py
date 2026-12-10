"""Codex longitudinal paper experiment: causal trend-quality breakout search."""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    SignalBatch,
    build_index_time_ok,
    build_shared_panel_feature_graph,
    compute_feature_batch,
    compute_signal_batch,
)
from strategies.api import build_board_time_ok as _build_board_time_ok

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "name": "codex_paper_2021_2025_target_search",
    "hypothesis": "Among ChiNext and STAR Market stocks, leaders with persistent multi-horizon momentum, controlled volatility, confirmed breakouts, and supportive market breadth can outperform a broad candidate pool under causal execution.",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "universe_assumption": {
        "type": "freeze_date_prefix_filter",
        "prefixes": ["300", "301", "688"],
        "filters": {"exclude_bj": True, "exclude_st": True},
        "universe_locked": True,
        "point_in_time_membership": False,
    },
    "validation": {"search_period": ["2021-01-01", "2025-12-31"], "future_prediction_claim": False},
    "expected_market_regimes": ["trend", "recovery", "risk_off"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
    "cross_section_specs": [
        {
            "source_col": "mf_momentum_quality",
            "output_col": "momentum_quality_rank",
            "pct_col": "momentum_quality_pct",
            "count_col": "momentum_quality_count",
            "method": "rank",
            "rank_method": "ordinal",
            "ascending": False,
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_acceleration",
            "output_col": "acceleration_rank",
            "pct_col": "acceleration_pct",
            "count_col": "acceleration_count",
            "method": "rank",
            "rank_method": "ordinal",
            "ascending": False,
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_volatility",
            "output_col": "volatility_rank",
            "pct_col": "volatility_pct",
            "count_col": "volatility_count",
            "method": "rank",
            "rank_method": "ordinal",
            "ascending": True,
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_above_ma60",
            "output_col": "market_above_ma60",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_positive_mom20",
            "output_col": "market_positive_mom20",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_reversal_cluster_candidate",
            "output_col": "market_reversal_cluster_count",
            "method": "sum",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_ret_1",
            "output_col": "market_mean_ret_1",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_ret_20",
            "output_col": "market_mean_ret_20",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_close_location",
            "output_col": "market_median_close_location",
            "method": "median",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
    ],
}

STRATEGY_SEMANTICS = {
    "strategy_type": "rule",
    "market": "A_share_growth_boards",
    "timeframe": "daily",
    "primary_signals": ["trend_quality", "breakout", "market_breadth"],
    "risk_profile": "concentrated_six_slot",
}

STRATEGY_DESCRIPTION = {
    "entry": "Select causal 60-day breakout leaders, gated low-position reversal shocks, or moderate leaders on exceptional cross-sectional strong-close days.",
    "exit": "Require a stronger five-day rebound before releasing winners while 20-day momentum remains negative; retain the short-trend, rolling-high drawdown, and sharp-loss protections.",
    "ranking": "Rank candidates by momentum quality, acceleration, low volatility, breakout proximity, and volume confirmation.",
    "risk": "The framework owns fills, T+1, price limits, suspended days, costs, slots, and NAV.",
}

STRATEGY_LIMITS: dict[str, int] = {}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    grouped = out.groupby("stock_code", sort=False)

    out["ret_1"] = grouped["close"].pct_change(1)
    out["mom_5"] = grouped["close"].pct_change(5)
    out["mom_20"] = grouped["close"].pct_change(20)
    out["mom_60"] = grouped["close"].pct_change(60)
    out["mom_120"] = grouped["close"].pct_change(120)
    out["ma_10"] = grouped["close"].transform(lambda values: values.rolling(10, min_periods=10).mean())
    out["ma_20"] = grouped["close"].transform(lambda values: values.rolling(20, min_periods=20).mean())
    out["ma_60"] = grouped["close"].transform(lambda values: values.rolling(60, min_periods=60).mean())
    out["prev_high_60"] = grouped["high"].transform(lambda values: values.shift(1).rolling(60, min_periods=40).max())
    out["prev_high_120"] = grouped["high"].transform(lambda values: values.shift(1).rolling(120, min_periods=80).max())
    out["prev_high_20"] = grouped["high"].transform(lambda values: values.shift(1).rolling(20, min_periods=15).max())
    out["prev_low_20"] = grouped["low"].transform(lambda values: values.shift(1).rolling(20, min_periods=15).min())
    out["prev_close"] = grouped["close"].shift(1)
    out["prior_5_return"] = (grouped["close"].shift(1) / grouped["close"].shift(6) - 1.0).replace(
        [np.inf, -np.inf], np.nan
    )
    out["prior_20_return"] = (grouped["close"].shift(1) / grouped["close"].shift(21) - 1.0).replace(
        [np.inf, -np.inf], np.nan
    )
    out["prior_20_max_ret_1"] = grouped["ret_1"].transform(
        lambda values: values.shift(1).rolling(20, min_periods=10).max()
    )
    out["volume_ma_20"] = grouped["volume"].transform(lambda values: values.rolling(20, min_periods=20).mean())
    out["volatility_20"] = grouped["ret_1"].transform(lambda values: values.rolling(20, min_periods=20).std())

    out["volume_ratio"] = (out["volume"] / out["volume_ma_20"]).replace([np.inf, -np.inf], np.nan)
    out["breakout_ratio"] = (out["close"] / out["prev_high_60"]).replace([np.inf, -np.inf], np.nan)
    out["breakout_120_ratio"] = (out["close"] / out["prev_high_120"]).replace([np.inf, -np.inf], np.nan)
    out["drawdown_from_prev_high_20"] = (out["close"] / out["prev_high_20"] - 1.0).replace([np.inf, -np.inf], np.nan)
    out["base_width_20"] = (out["prev_high_20"] / out["prev_low_20"] - 1.0).replace([np.inf, -np.inf], np.nan)
    out["gap_return"] = (out["open"] / out["prev_close"] - 1.0).replace([np.inf, -np.inf], np.nan)
    bar_range = (out["high"] - out["low"]).replace(0.0, np.nan)
    out["close_location"] = ((out["close"] - out["low"]) / bar_range).replace([np.inf, -np.inf], np.nan)
    out["trend_spread"] = (out["ma_20"] / out["ma_60"] - 1.0).replace([np.inf, -np.inf], np.nan)
    out["mf_momentum_quality"] = (
        0.20 * out["mom_5"]
        + 0.45 * out["mom_20"]
        + 0.25 * out["mom_60"]
        + 0.10 * out["mom_120"]
        - 0.35 * out["volatility_20"]
    ).replace([np.inf, -np.inf], np.nan)
    out["mf_acceleration"] = (out["mom_20"] - out["mom_60"] / 3.0).replace([np.inf, -np.inf], np.nan)
    out["mf_volatility"] = out["volatility_20"].replace([np.inf, -np.inf], np.nan)
    out["mf_above_ma60"] = (out["close"] > out["ma_60"]).astype(float)
    out["mf_positive_mom20"] = (out["mom_20"] > 0.0).astype(float)
    out["mf_ret_1"] = out["ret_1"]
    out["mf_ret_20"] = out["mom_20"]
    out["mf_close_location"] = out["close_location"]
    out["mf_reversal_cluster_candidate"] = (
        out["ret_1"].between(0.095, 0.215)
        & (out["prior_20_max_ret_1"] < 0.095)
        & (out["prior_5_return"] < -0.08)
        & (out["prior_20_return"] < -0.12)
        & out["volume_ratio"].between(0.70, 8.0)
        & (out["close_location"] > 0.65)
        & (out["breakout_120_ratio"] < 0.90)
    ).astype(float)
    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    required = {
        "momentum_quality_pct",
        "acceleration_pct",
        "volatility_pct",
        "market_above_ma60",
        "market_positive_mom20",
        "market_reversal_cluster_count",
        "market_mean_ret_1",
        "market_mean_ret_20",
        "market_median_close_location",
        "ret_1",
        "mom_5",
        "mom_20",
        "mom_60",
        "ma_10",
        "ma_20",
        "ma_60",
        "volume_ratio",
        "breakout_ratio",
        "breakout_120_ratio",
        "drawdown_from_prev_high_20",
        "base_width_20",
        "gap_return",
        "close_location",
        "trend_spread",
        "prior_5_return",
        "prior_20_return",
        "prior_20_max_ret_1",
    }
    missing = sorted(required - set(out.columns), key=str.casefold)
    if missing:
        raise ValueError(f"signal stage is missing declared features: {missing}")

    momentum_pct = pd.to_numeric(out["momentum_quality_pct"], errors="coerce")
    acceleration_pct = pd.to_numeric(out["acceleration_pct"], errors="coerce")
    volatility_pct = pd.to_numeric(out["volatility_pct"], errors="coerce")
    breadth = pd.to_numeric(out["market_above_ma60"], errors="coerce")
    breadth_momentum = pd.to_numeric(out["market_positive_mom20"], errors="coerce")
    reversal_cluster_count = pd.to_numeric(out["market_reversal_cluster_count"], errors="coerce")
    market_mean_ret_1 = pd.to_numeric(out["market_mean_ret_1"], errors="coerce")
    market_mean_ret_20 = pd.to_numeric(out["market_mean_ret_20"], errors="coerce")
    market_median_close_location = pd.to_numeric(out["market_median_close_location"], errors="coerce")

    primary_breakout = (
        (out["close"] > out["ma_10"])
        & (out["ma_10"] > out["ma_20"])
        & (out["ma_20"] > out["ma_60"])
        & out["mom_20"].between(0.10, 0.55)
        & (out["mom_60"] > 0.15)
        & out["breakout_ratio"].between(1.00, 1.06)
        & (out["breakout_120_ratio"] < 0.996)
        & out["volume_ratio"].between(1.30, 3.5)
        & out["ret_1"].between(0.01, 0.095)
        & (momentum_pct <= 0.06)
        & (acceleration_pct <= 0.15)
        & (volatility_pct <= 0.60)
        & (breadth >= 0.38)
        & (breadth_momentum >= 0.34)
    )
    reversal_cluster = (
        out["ret_1"].between(0.095, 0.15)
        & (out["prior_20_max_ret_1"] < 0.095)
        & (out["prior_5_return"] < -0.08)
        & (out["prior_20_return"] < -0.12)
        & out["volume_ratio"].between(0.80, 3.0)
        & (out["close_location"] > 0.65)
        & (out["breakout_120_ratio"] < 0.90)
        & (reversal_cluster_count >= 10.0)
        & ((out["prior_20_return"] <= -0.20) | ((market_mean_ret_20 > -0.05) & (market_mean_ret_1 > 0.015)))
        & ((reversal_cluster_count < 100.0) | (breadth_momentum <= 0.08))
    )
    breadth_thrust_leader = (
        (market_median_close_location > 0.914174)
        & out["ret_1"].between(0.020, 0.119)
        & out["mom_20"].between(-0.08, 1.00)
        & (out["close"] >= out["ma_20"] * 0.95)
        & out["volume_ratio"].between(0.50, 6.00)
        & (out["close_location"] >= 0.50)
    )
    buy_cond = primary_breakout | reversal_cluster | breadth_thrust_leader
    breadth_time_exit_3 = (
        breadth_thrust_leader.groupby(out["stock_code"], sort=False).shift(3, fill_value=False).fillna(False)
    )
    breadth_time_exit_4 = (
        breadth_thrust_leader.groupby(out["stock_code"], sort=False).shift(4, fill_value=False).fillna(False)
    )
    breadth_time_exit = (breadth_time_exit_3 & (out["ret_1"] > 0.01)) | breadth_time_exit_4
    positive_release = (
        (out["ret_1"] > 0.035)
        & (out["mom_20"] < 0.28)
        & (((out["mom_20"] >= 0.0) & (out["mom_5"] > 0.055)) | ((out["mom_20"] < 0.0) & (out["mom_5"] > 0.10)))
    )
    sell_cond = (
        positive_release
        | breadth_time_exit
        | ((out["close"] < out["ma_10"]) & (out["mom_5"] < -0.02))
        | ((out["drawdown_from_prev_high_20"] < -0.12) & (out["mom_5"] < 0.0))
        | (out["ret_1"] < -0.085)
    )

    trend_priority = (
        0.34 * (1.0 - momentum_pct)
        + 0.24 * (1.0 - acceleration_pct)
        + 0.12 * (1.0 - volatility_pct)
        + 0.15 * out["trend_spread"].clip(-0.2, 0.5)
        + 0.10 * (out["breakout_ratio"] - 0.95).clip(-0.2, 0.3)
        + 0.05 * (out["volume_ratio"] - 1.0).clip(-1.0, 3.0)
    ).replace([np.inf, -np.inf], np.nan)
    reversal_priority = (
        0.60 - 1.50 * out["ret_1"] - 0.10 * out["prior_20_return"] + 0.02 * out["close_location"]
    ).replace([np.inf, -np.inf], np.nan)
    out["candidate_priority"] = trend_priority.where(~reversal_cluster, reversal_priority)
    out.loc[primary_breakout, "candidate_priority"] = trend_priority.loc[primary_breakout] + 0.10
    out.loc[breadth_thrust_leader & ~primary_breakout & ~reversal_cluster, "candidate_priority"] = (
        0.25 + 2.0 * out.loc[breadth_thrust_leader & ~primary_breakout & ~reversal_cluster, "ret_1"]
    )
    out["candidate_priority"] = out["candidate_priority"].fillna(-1.0e12).astype(float)
    return buy_cond.fillna(False), sell_cond.fillna(False), out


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
    graph_id="strategy_library.generated.codex_paper_2021_2025_target_search",
    input_names=("open", "high", "low", "close", "volume"),
    output_names=(
        "ret_1",
        "mom_5",
        "mom_20",
        "mom_60",
        "mom_120",
        "ma_10",
        "ma_20",
        "ma_60",
        "prev_high_60",
        "prev_high_120",
        "prev_high_20",
        "prev_low_20",
        "prev_close",
        "prior_5_return",
        "prior_20_return",
        "prior_20_max_ret_1",
        "volume_ma_20",
        "volatility_20",
        "volume_ratio",
        "breakout_ratio",
        "breakout_120_ratio",
        "drawdown_from_prev_high_20",
        "base_width_20",
        "gap_return",
        "close_location",
        "trend_spread",
        "mf_momentum_quality",
        "mf_acceleration",
        "mf_volatility",
        "mf_above_ma60",
        "mf_positive_mom20",
        "mf_ret_1",
        "mf_ret_20",
        "mf_close_location",
        "mf_reversal_cluster_candidate",
    ),
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH
