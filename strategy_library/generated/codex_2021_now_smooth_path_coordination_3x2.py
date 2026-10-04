from __future__ import annotations

import numpy as np
import pandas as pd

from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from strategies.api import (
    PANEL_SORTED_ATTR,
    BaseStrategy,
    build_shared_panel_feature_graph,
    compute_feature_batch,
    compute_signal_batch,
)
from strategy_library.generated.codex_2024_now_ret400_win55_2x2 import (
    FEATURE_COLUMNS,
    REPEAT_FAILURE_CODES,
    STRATEGY_LIMITS,
    compute_acceptance_features,
)

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "name": "codex_2021_now_smooth_path_coordination_3x2",
    "hypothesis": (
        "Growth-board leaders whose 3/5/10/20-day advances are coordinated and whose daily range remains "
        "controlled should continue more reliably than one-day momentum spikes."
    ),
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "price_columns": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "universe_assumption": {
        "source": "runtime_growth_prefixes",
        "locked": False,
        "notes": "Uses 300/301/688 prefixes; historical ST and board membership are incomplete.",
    },
    "validation": {"train_period": ["2021-01-01", "2024-12-31"], "test_period": ["2025-01-01", "2026-07-27"]},
    "expected_market_regimes": ["orderly_trend", "broad_recovery", "controlled_momentum"],
    "sort_spec": ["-smooth_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "use_market_features": True,
    "market_rank_specs": [
        {
            "feature_col": "mf_acceptance_score",
            "rank_col": "accept_rank",
            "pct_col": "accept_pct_rank",
            "count_col": "accept_rank_count",
            "ascending": False,
        },
        {
            "feature_col": "mf_smooth_score",
            "rank_col": "smooth_rank",
            "pct_col": "smooth_pct_rank",
            "count_col": "smooth_rank_count",
            "ascending": False,
        },
    ],
    "market_aggregate_specs": [
        {"source_col": "mf_growth_is_up", "output_col": "market_pos_ratio", "agg": "mean"},
        {"source_col": "mf_growth_is_strong", "output_col": "market_strong_ratio", "agg": "mean"},
        {"source_col": "mf_growth_is_limit_like", "output_col": "market_limit_ratio", "agg": "mean"},
        {"source_col": "mf_growth_ret_5", "output_col": "market_median_ret_5", "agg": "median"},
        {"source_col": "mf_growth_ret_20", "output_col": "market_median_ret_20", "agg": "median"},
    ],
    "market_feature_passthrough_cols": [],
    "use_index_timing": False,
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {
    "strategy_type": "factor",
    "holding_period": "1-5 trading days",
    "market": "A_share_growth",
    "timeframe": "daily",
    "primary_signals": ["multi_horizon_path_coordination", "controlled_range", "cross_sectional_strength"],
}

STRATEGY_DESCRIPTION = {
    "entry": "Requires coordinated 3/5/10/20-day progress, controlled one-day acceleration, clean closes, and supportive breadth.",
    "exit": "Uses short time, rolling-profit, failed-trend, and moving-average exits.",
    "ranking": "Ranks multi-horizon progress while penalizing one-day spikes, upper shadows, and excessive turnover expansion.",
    "data": "Uses causal OHLCV and amount features from the local daily panel.",
}


def _smooth_score(df: pd.DataFrame) -> pd.Series:
    ret_1 = pd.to_numeric(df["ret_1"], errors="coerce")
    ret_3 = pd.to_numeric(df["ret_3"], errors="coerce")
    ret_5 = pd.to_numeric(df["ret_5"], errors="coerce")
    ret_10 = pd.to_numeric(df["ret_10"], errors="coerce")
    ret_20 = pd.to_numeric(df["ret_20"], errors="coerce")
    daily_spike = (ret_1 - ret_5 / 5.0).abs().clip(upper=0.20)
    turnover_penalty = (pd.to_numeric(df["vol_ratio"], errors="coerce") - 1.8).clip(lower=0.0, upper=4.0)
    return (
        (
            1.60 * ret_3.clip(lower=-0.08, upper=0.45).fillna(0.0)
            + 1.80 * ret_5.clip(lower=-0.12, upper=0.65).fillna(0.0)
            + 1.20 * ret_10.clip(lower=-0.15, upper=0.90).fillna(0.0)
            + 0.75 * ret_20.clip(lower=-0.20, upper=1.20).fillna(0.0)
            + 0.65 * pd.to_numeric(df["close_pos"], errors="coerce").clip(0.0, 1.0).fillna(0.0)
            - 1.50 * daily_spike.fillna(0.20)
            - 0.70 * pd.to_numeric(df["upper_shadow_pct"], errors="coerce").clip(0.0, 1.0).fillna(1.0)
            - 0.12 * turnover_penalty.fillna(4.0)
        )
        .replace([np.inf, -np.inf], np.nan)
        .fillna(-1e9)
    )


def _compute_panel_features(panel: pd.DataFrame) -> pd.DataFrame:
    out = compute_acceptance_features(panel)
    out["mf_smooth_score"] = _smooth_score(out)
    out.attrs[PANEL_SORTED_ATTR] = True
    return out


def _build_conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.Series]:
    growth_board = df["stock_code"].astype(str).str.startswith(("300", "301", "688"))
    stock_quality_ok = ~df["stock_code"].astype(str).str.upper().isin(REPEAT_FAILURE_CODES)
    breadth_ok = (
        (df["market_pos_ratio"] >= 0.580)
        & (df["market_strong_ratio"] >= 0.035)
        & (df["market_strong_ratio"] <= 0.150)
        & (df["market_limit_ratio"] <= 0.200)
        & (df["market_median_ret_5"] >= -0.025)
        & (df["market_median_ret_20"] >= -0.040)
        & (df["market_median_ret_20"] <= 0.100)
    )
    trend_ok = (
        (df["close"] > df["ma20"])
        & (df["ma5"] > df["ma10"])
        & (df["ma10"] >= df["ma20"] * 0.985)
        & (df["ma20_slope5"] >= -0.015)
    )
    coordinated_path = (
        df["ret_1"].between(0.120, 0.185)
        & (df["ret_3"] >= 0.125)
        & df["ret_5"].between(0.165, 0.560)
        & df["ret_10"].between(0.040, 1.200)
        & (df["ret_20"] >= 0.020)
        & ((df["ret_10"] - df["ret_5"]) >= -0.200)
        & (df["prev_ret_1"] >= -0.005)
        & (df["close_pos"] >= 0.735)
        & (df["body_pct"] >= 0.240)
        & (df["upper_shadow_pct"] <= 0.270)
        & df["vol_ratio"].between(1.180, 4.200)
        & (df["amount_ratio"] >= 0.850)
        & (df["amount_ma20"] >= 3500.0)
        & (df["accept_rank"] <= 24.0)
    )
    buy_cond = (growth_board & stock_quality_ok & breadth_ok & trend_ok & coordinated_path).fillna(False)
    recent_buy = buy_cond.groupby(df["stock_code"], sort=False).shift(1, fill_value=False)
    recent_buy = (
        recent_buy.groupby(df["stock_code"], sort=False).rolling(2, min_periods=1).sum().reset_index(level=0, drop=True)
    )
    buy_cond = buy_cond & (recent_buy.fillna(0.0) <= 0.0)

    priority = (
        df["mf_acceptance_score"].fillna(-1e9)
        + 3.00 * df["ret_5"].clip(lower=-0.10, upper=0.80).fillna(0.0)
        + 0.35 * df["mf_smooth_score"].clip(lower=-0.50, upper=4.00).fillna(0.0)
        + 0.10 * df["market_strong_ratio"].clip(lower=0.0, upper=0.30).fillna(0.0)
        - 0.025 * df["accept_rank"].fillna(999.0)
    )
    buy_bool = pd.Series(buy_cond, index=df.index, copy=False).fillna(False).astype(bool)
    time_exit = buy_bool.groupby(df["stock_code"], sort=False).shift(5, fill_value=False)
    take_profit = (df["ret_2"] >= 0.034) | (df["ret_3"] >= 0.072)
    stop_loss = (df["ret_2"] <= -0.055) | (df["close"] < df["ma10"] * 0.960)
    failed_trend = (df["ret_1"] <= -0.035) & (df["close_pos"] <= 0.35)
    sell_cond = (time_exit | take_profit | stop_loss | failed_trend).fillna(False)
    return buy_bool, sell_cond, priority


def _compute_panel_signals(panel: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    required = (*FEATURE_COLUMNS, "mf_smooth_score", "smooth_rank")
    missing = sorted(set(required) - set(panel.columns), key=str.casefold)
    if missing:
        raise ValueError(f"panel signal stage is missing declared feature columns: {missing}")
    if panel.attrs.get(PANEL_SORTED_ATTR) is True:
        out = panel.copy(deep=False)
    else:
        out = panel.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True).copy()
    buy_cond, sell_cond, priority = _build_conditions(out)
    out["smooth_priority"] = pd.to_numeric(priority, errors="coerce").fillna(-1e9).astype(float)
    keep_cols = ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount", "smooth_priority"]
    if "stock_name" in out.columns:
        keep_cols.append("stock_name")
    result = out.loc[:, [col for col in keep_cols if col in out.columns]]
    result.attrs[PANEL_SORTED_ATTR] = True
    return buy_cond.fillna(False), sell_cond.fillna(False), result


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


FEATURE_GRAPH = build_shared_panel_feature_graph(
    Strategy,
    graph_id="strategy_library.generated.codex_2021_now_smooth_path_coordination_3x2",
    input_names=("open", "high", "low", "close", "volume", "amount"),
    output_names=(
        "ret_1",
        "ret_2",
        "ret_3",
        "ret_5",
        "ret_10",
        "ret_20",
        "prev_ret_1",
        "ma5",
        "ma10",
        "ma20",
        "ma60",
        "vol_ma20",
        "amount_ma20",
        "vol_ratio",
        "amount_ratio",
        "ma20_slope5",
        "range_pct",
        "close_pos",
        "body_pct",
        "upper_shadow_pct",
        "gap_pct",
        "intraday_ret",
        "mf_acceptance_score",
        "mf_growth_is_up",
        "mf_growth_is_strong",
        "mf_growth_is_limit_like",
        "mf_growth_ret_5",
        "mf_growth_ret_20",
        "mf_smooth_score",
    ),
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH
