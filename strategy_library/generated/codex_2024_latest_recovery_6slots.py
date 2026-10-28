"""Draft growth-board acceptance strategy; six slots, fixed-window research."""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    SignalBatch,
    build_shared_panel_feature_graph,
    compute_feature_batch,
    compute_signal_batch,
)

PARAMS = {
    "return_floor": 0.1,
    "body_floor": 0.5,
    "location_floor": 0.74,
    "gap_ceiling": 0.05,
    "volume_floor": 1.2,
    "rank_ceiling": 24.0,
    "positive_floor": 0.65,
    "strong_floor": 0.02,
    "strong_ceiling": 0.25,
    "market20_ceiling": 0.12,
    "return3_floor": 0.125,
    "return5_floor": 0.12,
    "history_weight": 5.0,
    "momentum_weight": 4.0,
}

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "codex_2024_latest_recovery_6slots",
    "hypothesis": "High-quality growth-stock expansion can persist when market participation is constructive without being indiscriminately overheated.",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "price_columns": ["amount"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
    "independence": {"signal_family": "moderate_growth_breadth_acceptance_6slots", "research_basis": "raw_market_data"},
    "universe_assumption": {
        "source": "runtime",
        "locked": False,
        "notes": "ChiNext and STAR Market prefixes supplied by the fixed runner; no symbol-specific exclusions.",
    },
    "expected_market_regimes": [
        "moderate_breadth_recovery",
        "constructive_growth_tape",
        "early_recovery_after_drawdown",
    ],
    "cross_section_specs": [
        {
            "source_col": "impulse_quality",
            "output_col": "quality_rank",
            "pct_col": "quality_percentile",
            "count_col": "quality_count",
            "method": "rank",
            "rank_method": "ordinal",
            "ascending": False,
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "positive_day",
            "output_col": "positive_fraction",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "strong_day",
            "output_col": "strong_fraction",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "hot_day",
            "output_col": "hot_fraction",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "ret_5",
            "output_col": "median_return_5",
            "method": "median",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "ret_20",
            "output_col": "median_return_20",
            "method": "median",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "volume_ratio",
            "output_col": "median_volume_ratio",
            "method": "median",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "ret_1",
            "output_col": "return_1_std",
            "method": "std",
            "ddof": 1,
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "opening_gap",
            "output_col": "median_opening_gap",
            "method": "median",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "close_location",
            "output_col": "median_close_location",
            "method": "median",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
    ],
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "entry": "Select high-quality growth-board expansion in moderate markets or early recovery, using liquidity, impulse rank and past settled price follow-through.",
    "exit": "Exit short momentum profits, two-session downside failure, trend failure or a lagged eligible entry event.",
    "ranking": "Prefer high-quality short acceleration, strong close acceptance and restrained upper shadows.",
    "data_assumptions": "All formulas use current or earlier bars; amount is CNY_thousand. The fixed runner buys next open, sells at the authorized after-hours signal close and owns T+1, tradability, costs and NAV.",
}
STRATEGY_LIMITS: dict[str, int] = {}


def _compute_panel_features(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.sort_values(["stock_code", "trade_date"], kind="mergesort").copy()
    g = out.groupby("stock_code", sort=False)
    for n in (1, 2, 3, 5, 10, 20):
        out[f"ret_{n}"] = g["close"].pct_change(n, fill_method=None)
    out["previous_return"] = out.groupby("stock_code", sort=False)["ret_1"].shift(1)
    for n in (5, 10, 20, 60):
        out[f"ma_{n}"] = g["close"].transform(lambda v: v.rolling(n, min_periods=n).mean())
    vol_mean = g["volume"].transform(lambda v: v.rolling(20, min_periods=20).mean())
    out["amount_mean"] = g["amount"].transform(lambda v: v.rolling(20, min_periods=20).mean())
    out["amount_base"] = g["amount"].transform(lambda v: v.shift(1).rolling(20, min_periods=20).mean())
    out["volume_ratio"] = out["volume"] / vol_mean
    out["amount_ratio"] = out["amount"] / out["amount_mean"]
    candle_range = (out["high"] - out["low"]).replace(0.0, np.nan)
    out["close_location"] = (out["close"] - out["low"]) / candle_range
    out["body_fraction"] = (out["close"] - out["open"]) / candle_range
    out["intraday_return"] = out["close"] / out["open"] - 1.0
    out["lower_shadow"] = (out[["open", "close"]].min(axis=1) - out["low"]).clip(lower=0.0) / candle_range
    out["upper_shadow"] = (out["high"] - out[["open", "close"]].max(axis=1)) / candle_range
    out["opening_gap"] = out["open"] / g["close"].shift(1) - 1.0
    out["trend_slope"] = out["ma_20"] / out.groupby("stock_code", sort=False)["ma_20"].shift(5) - 1.0
    out["impulse_quality"] = (
        2.4 * out["ret_3"].clip(-0.08, 0.50)
        + 1.8 * out["ret_5"].clip(-0.10, 0.70)
        + 0.9 * out["ret_20"].clip(-0.15, 1.10)
        + out["close_location"].clip(0.0, 1.0)
        + 0.45 * out["body_fraction"].clip(-0.5, 1.0)
        + 0.35 * np.log1p(out["volume_ratio"].clip(0.0, 8.0))
        - 0.70 * out["upper_shadow"].clip(0.0, 1.0)
        - 0.25 * out["opening_gap"].clip(0.0, 0.12)
    )
    out["positive_day"] = (out["ret_1"] > 0.0).astype(float)
    out["strong_day"] = (out["ret_1"] > 0.05).astype(float)
    out["hot_day"] = (out["ret_1"] > 0.095).astype(float)
    historical_impulse = (
        (out["ret_1"] >= 0.10) & (out["close_location"] >= 0.65) & (out["volume_ratio"] >= 0.80)
    ).fillna(False)
    settled_impulse = historical_impulse.groupby(out["stock_code"], sort=False).shift(2, fill_value=False)
    settled_return = out["close"] / g["open"].shift(1) - 1.0
    event_count = (
        settled_impulse.astype(float)
        .groupby(out["stock_code"], sort=False)
        .transform(lambda v: v.rolling(250, min_periods=1).sum())
    )
    event_wins = (
        (settled_impulse & (settled_return > 0.002))
        .astype(float)
        .groupby(out["stock_code"], sort=False)
        .transform(lambda v: v.rolling(250, min_periods=1).sum())
    )
    event_returns = (
        settled_return.where(settled_impulse, 0.0)
        .groupby(out["stock_code"], sort=False)
        .transform(lambda v: v.rolling(250, min_periods=1).sum())
    )
    out["historical_impulse_count"] = event_count
    out["historical_impulse_win"] = event_wins / event_count.replace(0.0, np.nan)
    out["historical_impulse_mean"] = event_returns / event_count.replace(0.0, np.nan)
    historical_gap = (
        out["opening_gap"].between(-0.120, -0.010)
        & (out["intraday_return"] >= 0.030)
        & out["ret_1"].between(-0.055, 0.019)
        & (out["close_location"] >= 0.62)
        & (out["lower_shadow"] >= 0.08)
        & out["ret_20"].between(-0.18, 0.65)
        & out["volume_ratio"].between(0.35, 4.50)
        & (out["amount_base"] >= 2500.0)
    ).fillna(False)
    settled_gap = historical_gap.groupby(out["stock_code"], sort=False).shift(5, fill_value=False)
    settled_gap_return = out["close"] / g["open"].shift(4) - 1.0
    gap_count = (
        settled_gap.astype(float)
        .groupby(out["stock_code"], sort=False)
        .transform(lambda values: values.rolling(500, min_periods=1).sum())
    )
    gap_wins = (
        (settled_gap & (settled_gap_return > 0.002))
        .astype(float)
        .groupby(out["stock_code"], sort=False)
        .transform(lambda values: values.rolling(500, min_periods=1).sum())
    )
    gap_returns = (
        settled_gap_return.where(settled_gap, 0.0)
        .groupby(out["stock_code"], sort=False)
        .transform(lambda values: values.rolling(500, min_periods=1).sum())
    )
    out["historical_gap_count"] = gap_count
    out["historical_gap_win"] = gap_wins / gap_count.replace(0.0, np.nan)
    out["historical_gap_mean"] = gap_returns / gap_count.replace(0.0, np.nan)
    return out.reindex(frame.index)


def _compute_panel_signals(frame: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = frame.sort_values(["stock_code", "trade_date"], kind="mergesort").copy()
    market = (
        (out["positive_fraction"] >= PARAMS["positive_floor"])
        & out["strong_fraction"].between(PARAMS["strong_floor"], PARAMS["strong_ceiling"])
        & (out["hot_fraction"] <= 0.20)
        & (out["median_return_5"] >= -0.0055)
        & out["median_return_20"].between(-0.05, PARAMS["market20_ceiling"])
    )
    trend = (
        (out["close"] > out["ma_20"])
        & (out["ma_5"] > out["ma_10"])
        & (out["ma_10"] >= out["ma_20"] * 0.985)
        & (out["trend_slope"] >= -0.015)
    )
    impulse = out["ret_1"].between(PARAMS["return_floor"], 0.185)
    acceptance = (
        impulse
        & (out["ret_3"] >= PARAMS["return3_floor"])
        & out["ret_5"].between(PARAMS["return5_floor"], 0.60)
        & (out["ret_20"] >= 0.02)
        & (out["previous_return"] >= -0.005)
        & (out["close_location"] >= PARAMS["location_floor"])
        & (out["body_fraction"] >= PARAMS["body_floor"])
        & (out["opening_gap"] <= PARAMS["gap_ceiling"])
        & (out["upper_shadow"] <= 0.27)
        & out["volume_ratio"].between(PARAMS["volume_floor"], 4.2)
        & (out["amount_ratio"] >= 0.85)
        & (out["amount_mean"] >= 3500.0)
        & (out["quality_rank"] <= PARAMS["rank_ceiling"])
    )
    recovery_market = (
        out["median_return_20"].between(-0.25, -0.04)
        & (out["median_return_5"] >= 0.025)
        & (out["positive_fraction"] >= 0.65)
        & out["strong_fraction"].between(0.08, 0.45)
        & (out["hot_fraction"] <= 0.40)
    )
    recovery_acceptance = (
        out["ret_1"].between(0.10, 0.195)
        & (out["ret_3"] >= 0.08)
        & (out["ret_5"] >= 0.12)
        & out["ret_20"].between(-0.40, 0.10)
        & (out["close"] > out["ma_5"])
        & (out["close_location"] >= 0.75)
        & (out["body_fraction"] >= 0.35)
        & out["volume_ratio"].between(1.30, 5.0)
        & (out["amount_mean"] >= 3500.0)
        & (out["quality_rank"] <= 50.0)
    )
    history_ok = (out["historical_impulse_count"] < 3.0) | (
        (out["historical_impulse_win"] >= 0.50) & (out["historical_impulse_mean"] >= 0.0)
    )
    grouped = out.groupby("stock_code", sort=False)

    def prior_market_mean(column: str, window: int) -> pd.Series:
        return grouped[column].transform(lambda values: values.shift(1).rolling(window, min_periods=window).mean())

    limit_mean_20 = prior_market_mean("hot_fraction", 20)
    return_20_mean_20 = prior_market_mean("median_return_20", 20)
    volatility_mean_5 = prior_market_mean("return_1_std", 5)
    return_20_mean_3 = prior_market_mean("median_return_20", 3)
    close_location_mean_10 = prior_market_mean("median_close_location", 10)
    opening_gap_mean_20 = prior_market_mean("median_opening_gap", 20)
    active_volume = out["median_volume_ratio"] > 1.40
    limit_cycle = (out["median_volume_ratio"] <= 1.40) & (limit_mean_20 > 0.04)
    turbulent_base = (
        (out["median_volume_ratio"] <= 1.40)
        & (limit_mean_20 <= 0.04)
        & (return_20_mean_20 <= 0.10)
        & (volatility_mean_5 > 0.03)
    )
    turbulent_reversal = turbulent_base & (
        (return_20_mean_3 <= -0.12)
        | (
            (return_20_mean_3 > -0.12)
            & (
                ((close_location_mean_10 <= 0.52) & (opening_gap_mean_20 > 0.0))
                | ((close_location_mean_10 > 0.52) & (out["median_return_5"] <= 0.02))
            )
        )
    )
    gap_regime = active_volume | limit_cycle | turbulent_reversal
    deep_gap_reversal = (
        out["opening_gap"].between(-0.120, -0.010)
        & (out["intraday_return"] >= 0.030)
        & out["ret_1"].between(-0.055, 0.019)
        & (out["close_location"] >= 0.62)
        & (out["lower_shadow"] >= 0.08)
        & out["ret_20"].between(-0.18, 0.65)
        & out["volume_ratio"].between(0.35, 4.50)
        & (out["amount_base"] >= 2500.0)
    )
    base_buy = (((market & trend & acceptance) | (recovery_market & recovery_acceptance)) & history_ok).fillna(False)
    recent_base = base_buy.groupby(out["stock_code"], sort=False).transform(
        lambda values: values.shift(1, fill_value=False).rolling(2, min_periods=1).sum()
    )
    base_buy = base_buy & (recent_base == 0.0)
    gap_buy = (gap_regime & deep_gap_reversal).fillna(False)
    buy = base_buy | gap_buy
    family = (
        pd.Series(np.where(gap_buy, 2.0, np.where(base_buy, 1.0, np.nan)), index=out.index, dtype=float)
        .groupby(out["stock_code"], sort=False)
        .ffill()
    )
    base_time_exit = base_buy.groupby(out["stock_code"], sort=False).shift(5, fill_value=False)
    gap_time_exit = gap_buy.groupby(out["stock_code"], sort=False).shift(5, fill_value=False)
    base_exit = (family == 1.0) & (
        (out["ret_2"] >= 0.034)
        | (out["ret_3"] >= 0.072)
        | (out["ret_2"] <= -0.055)
        | (out["close"] < out["ma_10"] * 0.96)
        | base_time_exit
    )
    gap_exit = (family == 2.0) & gap_time_exit
    sell = (base_exit | gap_exit).fillna(False)
    base_score = (
        out["impulse_quality"]
        + PARAMS["momentum_weight"] * out["ret_5"].clip(-0.10, 0.80)
        - 0.025 * out["quality_rank"]
        + PARAMS["history_weight"]
        * (out["historical_impulse_win"].fillna(0.5) + 2.0 * out["historical_impulse_mean"].fillna(0.0).clip(-0.1, 0.2))
    )
    gap_score = (
        1.50 * out["intraday_return"].clip(-0.05, 0.20)
        - 0.80 * out["opening_gap"].clip(-0.12, 0.05)
        + 0.40 * out["close_location"].clip(0.0, 1.0)
        + 0.20 * out["ret_20"].clip(-0.30, 0.80)
        + 0.10 * out["historical_gap_win"].fillna(0.50)
    )
    score = base_score.where(~gap_buy, 100.0 + gap_score)
    out["candidate_priority"] = score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
    return buy.reindex(frame.index), sell.reindex(frame.index), out.reindex(frame.index)


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)


Strategy.FEATURE_GRAPH = build_shared_panel_feature_graph(
    Strategy,
    graph_id=STRATEGY_META["name"],
    input_names=("open", "high", "low", "close", "volume", "amount"),
    output_names=(
        "ret_1",
        "ret_2",
        "ret_3",
        "ret_5",
        "ret_10",
        "ret_20",
        "previous_return",
        "ma_5",
        "ma_10",
        "ma_20",
        "ma_60",
        "amount_mean",
        "amount_base",
        "volume_ratio",
        "amount_ratio",
        "close_location",
        "body_fraction",
        "intraday_return",
        "lower_shadow",
        "upper_shadow",
        "opening_gap",
        "trend_slope",
        "impulse_quality",
        "positive_day",
        "strong_day",
        "hot_day",
        "historical_impulse_count",
        "historical_impulse_win",
        "historical_impulse_mean",
        "historical_gap_count",
        "historical_gap_win",
        "historical_gap_mean",
    ),
)
