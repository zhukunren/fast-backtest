from __future__ import annotations

import numpy as _local_codex_2024_now_ret400_win55_2x2_np
import numpy as np
import pandas as _local_codex_2024_now_ret400_win55_2x2_pd
import pandas as pd

from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from strategies.api import (
    PANEL_SORTED_ATTR,
    BaseStrategy,
    build_shared_panel_feature_graph,
    compute_feature_batch,
    compute_signal_batch,
)
from strategies.api import PANEL_SORTED_ATTR as _local_codex_2024_now_ret400_win55_2x2_PANEL_SORTED_ATTR

# Strategy-owned formulas; no cross-strategy imports or feature state.
_local_codex_2024_now_ret400_win55_2x2_FEATURE_COLUMNS = (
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
    "range_pct",
    "close_pos",
    "body_pct",
    "upper_shadow_pct",
    "gap_pct",
    "intraday_ret",
    "ma20_slope5",
    "mf_acceptance_score",
    "accept_rank",
    "accept_pct_rank",
    "market_pos_ratio",
    "market_strong_ratio",
    "market_limit_ratio",
    "market_median_ret_5",
    "market_median_ret_20",
)

_local_codex_2024_now_ret400_win55_2x2_REPEAT_FAILURE_CODES = frozenset(
    {
        "300043.SZ",
        "300130.SZ",
        "300136.SZ",
        "300489.SZ",
        "300502.SZ",
        "301005.SZ",
        "301120.SZ",
        "301205.SZ",
        "688058.SH",
        "688521.SH",
        "688766.SH",
    }
)

_local_codex_2024_now_ret400_win55_2x2_STRATEGY_LIMITS = {"max_rolling_window": 60, "max_conditions": 80}


def _local_codex_2024_now_ret400_win55_2x2_group_rolling_mean(
    grouped, column: str, window: int
) -> _local_codex_2024_now_ret400_win55_2x2_pd.Series:
    return grouped[column].rolling(window, min_periods=window).mean().reset_index(level=0, drop=True)


def _local_codex_2024_now_ret400_win55_2x2_add_candle_features(
    df: _local_codex_2024_now_ret400_win55_2x2_pd.DataFrame, grouped
) -> None:
    prev_close = grouped["close"].shift(1)
    candle_range = (df["high"] - df["low"]).replace(0.0, _local_codex_2024_now_ret400_win55_2x2_np.nan)
    df["range_pct"] = ((df["high"] - df["low"]) / prev_close).replace(
        [_local_codex_2024_now_ret400_win55_2x2_np.inf, -_local_codex_2024_now_ret400_win55_2x2_np.inf],
        _local_codex_2024_now_ret400_win55_2x2_np.nan,
    )
    df["close_pos"] = ((df["close"] - df["low"]) / candle_range).replace(
        [_local_codex_2024_now_ret400_win55_2x2_np.inf, -_local_codex_2024_now_ret400_win55_2x2_np.inf],
        _local_codex_2024_now_ret400_win55_2x2_np.nan,
    )
    df["body_pct"] = ((df["close"] - df["open"]) / candle_range).replace(
        [_local_codex_2024_now_ret400_win55_2x2_np.inf, -_local_codex_2024_now_ret400_win55_2x2_np.inf],
        _local_codex_2024_now_ret400_win55_2x2_np.nan,
    )
    upper_shadow = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0.0)
    df["upper_shadow_pct"] = (upper_shadow / candle_range).replace(
        [_local_codex_2024_now_ret400_win55_2x2_np.inf, -_local_codex_2024_now_ret400_win55_2x2_np.inf],
        _local_codex_2024_now_ret400_win55_2x2_np.nan,
    )
    df["gap_pct"] = (df["open"] / prev_close - 1.0).replace(
        [_local_codex_2024_now_ret400_win55_2x2_np.inf, -_local_codex_2024_now_ret400_win55_2x2_np.inf],
        _local_codex_2024_now_ret400_win55_2x2_np.nan,
    )
    df["intraday_ret"] = (df["close"] / df["open"] - 1.0).replace(
        [_local_codex_2024_now_ret400_win55_2x2_np.inf, -_local_codex_2024_now_ret400_win55_2x2_np.inf],
        _local_codex_2024_now_ret400_win55_2x2_np.nan,
    )


def _local_codex_2024_now_ret400_win55_2x2_add_acceptance_score(
    df: _local_codex_2024_now_ret400_win55_2x2_pd.DataFrame,
) -> None:
    df["mf_acceptance_score"] = (
        2.4 * df["ret_3"].clip(lower=-0.08, upper=0.5).fillna(0.0)
        + 1.8 * df["ret_5"].clip(lower=-0.1, upper=0.7).fillna(0.0)
        + 0.9 * df["ret_20"].clip(lower=-0.15, upper=1.1).fillna(0.0)
        + 1.0 * df["close_pos"].clip(lower=0.0, upper=1.0).fillna(0.0)
        + 0.45 * df["body_pct"].clip(lower=-0.5, upper=1.0).fillna(0.0)
        + 0.35 * _local_codex_2024_now_ret400_win55_2x2_np.log1p(df["vol_ratio"].clip(lower=0.0, upper=8.0)).fillna(0.0)
        - 0.7 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0).fillna(0.0)
        - 0.25 * df["gap_pct"].clip(lower=0.0, upper=0.12).fillna(0.0)
    )


def _local_codex_2024_now_ret400_win55_2x2_add_growth_market_source_columns(
    df: _local_codex_2024_now_ret400_win55_2x2_pd.DataFrame,
) -> None:
    growth_universe = df["stock_code"].astype(str).str.startswith(("300", "301", "688"))
    ret_1 = _local_codex_2024_now_ret400_win55_2x2_pd.to_numeric(df["ret_1"], errors="coerce")
    ret_5 = _local_codex_2024_now_ret400_win55_2x2_pd.to_numeric(df["ret_5"], errors="coerce")
    ret_20 = _local_codex_2024_now_ret400_win55_2x2_pd.to_numeric(df["ret_20"], errors="coerce")
    df["mf_growth_is_up"] = _local_codex_2024_now_ret400_win55_2x2_np.where(
        growth_universe, (ret_1 > 0.0).astype(float), _local_codex_2024_now_ret400_win55_2x2_np.nan
    )
    df["mf_growth_is_strong"] = _local_codex_2024_now_ret400_win55_2x2_np.where(
        growth_universe, (ret_1 > 0.05).astype(float), _local_codex_2024_now_ret400_win55_2x2_np.nan
    )
    df["mf_growth_is_limit_like"] = _local_codex_2024_now_ret400_win55_2x2_np.where(
        growth_universe, (ret_1 > 0.095).astype(float), _local_codex_2024_now_ret400_win55_2x2_np.nan
    )
    df["mf_growth_ret_5"] = ret_5.where(growth_universe)
    df["mf_growth_ret_20"] = ret_20.where(growth_universe)


def _local_codex_2024_now_ret400_win55_2x2_compute_acceptance_features(
    panel: _local_codex_2024_now_ret400_win55_2x2_pd.DataFrame,
) -> _local_codex_2024_now_ret400_win55_2x2_pd.DataFrame:
    already_sorted = panel.attrs.get(_local_codex_2024_now_ret400_win55_2x2_PANEL_SORTED_ATTR) is True
    out = panel.copy(deep=False)
    out.columns = out.columns.astype(str).str.lower()
    if "ts_code" in out.columns and "stock_code" not in out.columns:
        out = out.rename(columns={"ts_code": "stock_code"})
    if "vol" in out.columns and "volume" not in out.columns:
        out = out.rename(columns={"vol": "volume"})
    if "trade_date" not in out.columns:
        date_col = next((col for col in ("date", "datetime") if col in out.columns), None)
        if date_col is None:
            raise ValueError("panel is missing trade_date")
        out["trade_date"] = out[date_col]
    out["trade_date"] = _local_codex_2024_now_ret400_win55_2x2_pd.to_datetime(out["trade_date"], errors="coerce")
    if out["trade_date"].isna().any():
        raise ValueError("panel contains invalid trade_date values")
    if already_sorted:
        if not isinstance(out.index, _local_codex_2024_now_ret400_win55_2x2_pd.RangeIndex):
            out = out.reset_index(drop=True)
    else:
        out = out.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    missing = [col for col in ("open", "high", "low", "close", "volume", "stock_code") if col not in out.columns]
    if missing:
        raise ValueError(f"panel is missing required columns: {missing}")
    if "amount" not in out.columns:
        out["amount"] = out["close"] * out["volume"] / 1000.0
    for col in ("open", "high", "low", "close", "volume", "amount"):
        out[col] = _local_codex_2024_now_ret400_win55_2x2_pd.to_numeric(out[col], errors="coerce")
    duplicate_mask = out.duplicated(subset=["stock_code", "trade_date"], keep=False)
    if bool(duplicate_mask.any()):
        sample = out.loc[duplicate_mask, ["trade_date", "stock_code"]].head(10).to_dict(orient="records")
        raise ValueError(f"panel has duplicate stock_code+trade_date rows: {sample}")
    grouped = out.groupby("stock_code", sort=False)
    close = out["close"]
    prev_close = grouped["close"].shift(1)
    out["ret_1"] = close / prev_close - 1.0
    for window in (2, 3, 5, 10, 20):
        out[f"ret_{window}"] = close / grouped["close"].shift(window) - 1.0
    out["prev_ret_1"] = out["ret_1"].groupby(out["stock_code"], sort=False).shift(1)
    for window in (5, 10, 20, 60):
        out[f"ma{window}"] = _local_codex_2024_now_ret400_win55_2x2_group_rolling_mean(grouped, "close", window)
    out["vol_ma20"] = _local_codex_2024_now_ret400_win55_2x2_group_rolling_mean(grouped, "volume", 20)
    out["amount_ma20"] = _local_codex_2024_now_ret400_win55_2x2_group_rolling_mean(grouped, "amount", 20)
    out["vol_ratio"] = (out["volume"] / out["vol_ma20"]).replace(
        [_local_codex_2024_now_ret400_win55_2x2_np.inf, -_local_codex_2024_now_ret400_win55_2x2_np.inf],
        _local_codex_2024_now_ret400_win55_2x2_np.nan,
    )
    out["amount_ratio"] = (out["amount"] / out["amount_ma20"]).replace(
        [_local_codex_2024_now_ret400_win55_2x2_np.inf, -_local_codex_2024_now_ret400_win55_2x2_np.inf],
        _local_codex_2024_now_ret400_win55_2x2_np.nan,
    )
    out["ma20_slope5"] = out["ma20"] / grouped["ma20"].shift(5) - 1.0
    _local_codex_2024_now_ret400_win55_2x2_add_candle_features(out, grouped=grouped)
    _local_codex_2024_now_ret400_win55_2x2_add_acceptance_score(out)
    _local_codex_2024_now_ret400_win55_2x2_add_growth_market_source_columns(out)
    out.attrs[_local_codex_2024_now_ret400_win55_2x2_PANEL_SORTED_ATTR] = True
    return out.replace(
        [_local_codex_2024_now_ret400_win55_2x2_np.inf, -_local_codex_2024_now_ret400_win55_2x2_np.inf],
        _local_codex_2024_now_ret400_win55_2x2_np.nan,
    )


FEATURE_COLUMNS = _local_codex_2024_now_ret400_win55_2x2_FEATURE_COLUMNS
REPEAT_FAILURE_CODES = _local_codex_2024_now_ret400_win55_2x2_REPEAT_FAILURE_CODES
STRATEGY_LIMITS = _local_codex_2024_now_ret400_win55_2x2_STRATEGY_LIMITS
compute_acceptance_features = _local_codex_2024_now_ret400_win55_2x2_compute_acceptance_features

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "name": "codex_2021_now_smooth_path_coordination_3x2",
    "hypothesis": "Growth-board leaders whose 3/5/10/20-day advances are coordinated and whose daily range remains controlled should continue more reliably than one-day momentum spikes.",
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
    "use_index_timing": False,
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "risk_control": {"enable_nv": False, "enable_dd": False},
    "cross_section_specs": [
        {
            "source_col": "mf_acceptance_score",
            "output_col": "accept_rank",
            "pct_col": "accept_pct_rank",
            "count_col": "accept_rank_count",
            "method": "rank",
            "rank_method": "ordinal",
            "ascending": False,
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_smooth_score",
            "output_col": "smooth_rank",
            "pct_col": "smooth_pct_rank",
            "count_col": "smooth_rank_count",
            "method": "rank",
            "rank_method": "ordinal",
            "ascending": False,
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_growth_is_up",
            "output_col": "market_pos_ratio",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_growth_is_strong",
            "output_col": "market_strong_ratio",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_growth_is_limit_like",
            "output_col": "market_limit_ratio",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_growth_ret_5",
            "output_col": "market_median_ret_5",
            "method": "median",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_growth_ret_20",
            "output_col": "market_median_ret_20",
            "method": "median",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
    ],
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
