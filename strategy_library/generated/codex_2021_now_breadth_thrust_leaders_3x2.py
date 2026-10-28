"""Breadth-thrust leaders selected on exceptionally strong market closes."""

from __future__ import annotations

import numpy as _local_codex_2021_now_growth_pullback_rebound_3x2_np
import numpy as _local_codex_2021_now_panel_utils_np
import pandas as _local_codex_2021_now_growth_pullback_rebound_3x2_pd
import pandas as _local_codex_2021_now_panel_utils_pd
import pandas as pd

from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from core.dataframe_utils import normalize_columns as _local_codex_2021_now_panel_utils_normalize_columns
from core.dataframe_utils import parse_trade_date as _local_codex_2021_now_panel_utils_parse_trade_date
from core.dataframe_utils import (
    validate_required_columns as _local_codex_2021_now_panel_utils_validate_required_columns,
)
from strategies.api import PANEL_SORTED_ATTR as _local_codex_2021_now_panel_utils_PANEL_SORTED_ATTR
from strategies.api import BaseStrategy, build_shared_panel_feature_graph, compute_feature_batch, compute_signal_batch

# Strategy-owned formulas; no cross-strategy imports or feature state.
_local_codex_2021_now_growth_pullback_rebound_3x2_STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "name": "codex_2021_now_growth_pullback_rebound_3x2",
    "hypothesis": "Moderate growth-board leaders can continue when market-wide opening gaps, intraday repair, close location, and lagged breadth identify a dislocation between recent stress and current demand.",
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
    "expected_market_regimes": [
        "deeply oversold tape with muted recent intraday repair",
        "broad opening repricing after stable participation",
        "market-wide strong-close thrust without limit chasing",
    ],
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
            "source_col": "mf_is_up",
            "output_col": "market_pos_ratio",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_gap",
            "output_col": "market_median_gap",
            "method": "median",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_intraday_ret",
            "output_col": "market_median_intraday_ret",
            "method": "median",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_ret_20",
            "output_col": "market_median_ret_20",
            "method": "median",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_close_pos",
            "output_col": "market_median_close_pos",
            "method": "median",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
    ],
}

_local_codex_2021_now_growth_pullback_rebound_3x2_STRATEGY_SEMANTICS = {
    "strategy_type": "rule",
    "market": "A_share_growth_boards",
    "timeframe": "daily",
    "style": "market_repair_dislocation",
    "holding_period": "three trading days",
}


_local_codex_2021_now_panel_utils_PANEL_ROW_ORDER = "__codex_panel_row_order__"


def _local_codex_2021_now_panel_utils_prepare_panel(
    panel: _local_codex_2021_now_panel_utils_pd.DataFrame,
) -> tuple[_local_codex_2021_now_panel_utils_pd.DataFrame, bool]:
    """Normalize a complete panel and sort it for causal stock-local transforms."""
    if not isinstance(panel, _local_codex_2021_now_panel_utils_pd.DataFrame):
        raise TypeError("panel must be a pandas DataFrame")
    source_marked_sorted = panel.attrs.get(_local_codex_2021_now_panel_utils_PANEL_SORTED_ATTR) is True
    out = _local_codex_2021_now_panel_utils_normalize_columns(panel.copy())
    out = _local_codex_2021_now_panel_utils_parse_trade_date(out)
    _local_codex_2021_now_panel_utils_validate_required_columns(out)
    if _local_codex_2021_now_panel_utils_PANEL_ROW_ORDER in out.columns:
        raise ValueError(f"panel column is reserved: {_local_codex_2021_now_panel_utils_PANEL_ROW_ORDER}")
    if "amount" not in out.columns:
        out["amount"] = out["close"] * out["volume"] / 1000.0
    out["stock_code"] = out["stock_code"].astype(str).str.strip().str.upper()
    out["amount"] = _local_codex_2021_now_panel_utils_pd.to_numeric(out["amount"], errors="raise")
    duplicate_mask = out.duplicated(["stock_code", "trade_date"], keep=False)
    if bool(duplicate_mask.any()):
        sample = out.loc[duplicate_mask, ["trade_date", "stock_code"]].head(10).to_dict(orient="records")
        raise ValueError(f"panel has duplicate stock_code+trade_date rows: {sample}")
    out[_local_codex_2021_now_panel_utils_PANEL_ROW_ORDER] = _local_codex_2021_now_panel_utils_np.arange(
        len(out), dtype="int64"
    )
    out = out.sort_values(
        ["stock_code", "trade_date", _local_codex_2021_now_panel_utils_PANEL_ROW_ORDER], kind="mergesort"
    ).reset_index(drop=True)
    return (out, source_marked_sorted)


def _local_codex_2021_now_panel_utils_group_rolling_mean(
    grouped, column: str, window: int
) -> _local_codex_2021_now_panel_utils_pd.Series:
    return grouped[column].rolling(window, min_periods=window).mean().reset_index(level=0, drop=True)


def _local_codex_2021_now_growth_pullback_rebound_3x2_safe_ratio(
    numerator: _local_codex_2021_now_growth_pullback_rebound_3x2_pd.Series,
    denominator: _local_codex_2021_now_growth_pullback_rebound_3x2_pd.Series,
) -> _local_codex_2021_now_growth_pullback_rebound_3x2_pd.Series:
    ratio = numerator / denominator.replace(0.0, _local_codex_2021_now_growth_pullback_rebound_3x2_np.nan)
    return ratio.replace(
        [
            _local_codex_2021_now_growth_pullback_rebound_3x2_np.inf,
            -_local_codex_2021_now_growth_pullback_rebound_3x2_np.inf,
        ],
        _local_codex_2021_now_growth_pullback_rebound_3x2_np.nan,
    )


def _local_codex_2021_now_panel_utils_restore_panel_order(
    out: _local_codex_2021_now_panel_utils_pd.DataFrame, *, source_marked_sorted: bool
) -> _local_codex_2021_now_panel_utils_pd.DataFrame:
    """Restore the caller's row order while preserving the sorted marker contract."""
    result = (
        out.sort_values(_local_codex_2021_now_panel_utils_PANEL_ROW_ORDER, kind="mergesort")
        .drop(columns=[_local_codex_2021_now_panel_utils_PANEL_ROW_ORDER])
        .reset_index(drop=True)
    )
    if source_marked_sorted:
        result.attrs[_local_codex_2021_now_panel_utils_PANEL_SORTED_ATTR] = True
    else:
        result.attrs.pop(_local_codex_2021_now_panel_utils_PANEL_SORTED_ATTR, None)
    return result


def _local_codex_2021_now_growth_pullback_rebound_3x2_compute_panel_formula_features(
    panel: _local_codex_2021_now_growth_pullback_rebound_3x2_pd.DataFrame,
) -> _local_codex_2021_now_growth_pullback_rebound_3x2_pd.DataFrame:
    out, source_marked_sorted = _local_codex_2021_now_panel_utils_prepare_panel(panel)
    grouped = out.groupby("stock_code", sort=False)
    close = out["close"]
    open_ = out["open"]
    low = out["low"]
    volume = out["volume"]
    amount = out["amount"]
    prev_close = grouped["close"].shift(1)
    out["ret_1"] = close / prev_close - 1.0
    for window in (5, 10, 20, 60, 120):
        out[f"ret_{window}"] = close / grouped["close"].shift(window) - 1.0
    out["ma5"] = _local_codex_2021_now_panel_utils_group_rolling_mean(grouped, "close", 5)
    out["ma10"] = _local_codex_2021_now_panel_utils_group_rolling_mean(grouped, "close", 10)
    out["ma20"] = _local_codex_2021_now_panel_utils_group_rolling_mean(grouped, "close", 20)
    shifted_amount = amount.groupby(out["stock_code"], sort=False).shift(1)
    shifted_volume = volume.groupby(out["stock_code"], sort=False).shift(1)
    out["amount_base_20"] = (
        shifted_amount.groupby(out["stock_code"], sort=False)
        .rolling(20, min_periods=20)
        .mean()
        .reset_index(level=0, drop=True)
    )
    out["volume_base_20"] = (
        shifted_volume.groupby(out["stock_code"], sort=False)
        .rolling(20, min_periods=20)
        .mean()
        .reset_index(level=0, drop=True)
    )
    out["volume_ratio"] = _local_codex_2021_now_growth_pullback_rebound_3x2_safe_ratio(volume, out["volume_base_20"])
    out["ma5_10"] = _local_codex_2021_now_growth_pullback_rebound_3x2_safe_ratio(out["ma5"], out["ma10"]) - 1.0
    candle_range = (out["high"] - low).replace(0.0, _local_codex_2021_now_growth_pullback_rebound_3x2_np.nan)
    out["gap_pct"] = _local_codex_2021_now_growth_pullback_rebound_3x2_safe_ratio(open_, prev_close) - 1.0
    out["intraday_ret"] = _local_codex_2021_now_growth_pullback_rebound_3x2_safe_ratio(close, open_) - 1.0
    out["close_pos"] = _local_codex_2021_now_growth_pullback_rebound_3x2_safe_ratio(close - low, candle_range)
    out["candidate_priority"] = (
        out["ret_1"]
        .replace(
            [
                _local_codex_2021_now_growth_pullback_rebound_3x2_np.inf,
                -_local_codex_2021_now_growth_pullback_rebound_3x2_np.inf,
            ],
            _local_codex_2021_now_growth_pullback_rebound_3x2_np.nan,
        )
        .fillna(-1000000000.0)
    )
    return _local_codex_2021_now_panel_utils_restore_panel_order(out, source_marked_sorted=source_marked_sorted)


def _local_codex_2021_now_growth_pullback_rebound_3x2_compute_market_repair_features(
    panel: _local_codex_2021_now_growth_pullback_rebound_3x2_pd.DataFrame,
) -> _local_codex_2021_now_growth_pullback_rebound_3x2_pd.DataFrame:
    out = _local_codex_2021_now_growth_pullback_rebound_3x2_compute_panel_formula_features(panel)
    out["mf_is_up"] = (out["ret_1"] > 0.0).fillna(False).astype(float)
    out["mf_gap"] = out["gap_pct"]
    out["mf_intraday_ret"] = out["intraday_ret"]
    out["mf_ret_20"] = out["ret_20"]
    out["mf_close_pos"] = out["close_pos"]
    return out


def _local_codex_2021_now_panel_utils_date_level_frame(
    panel: _local_codex_2021_now_panel_utils_pd.DataFrame, columns: tuple[str, ...]
) -> _local_codex_2021_now_panel_utils_pd.DataFrame:
    """Return one market row per date, ordered before any date-level rolling."""
    selected = panel.loc[:, ["trade_date", *columns]].drop_duplicates("trade_date", keep="first")
    return selected.sort_values("trade_date", kind="mergesort").reset_index(drop=True)


date_level_frame = _local_codex_2021_now_panel_utils_date_level_frame
prepare_panel = _local_codex_2021_now_panel_utils_prepare_panel
restore_panel_order = _local_codex_2021_now_panel_utils_restore_panel_order

STRATEGY_META = dict(_local_codex_2021_now_growth_pullback_rebound_3x2_STRATEGY_META)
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

STRATEGY_SEMANTICS = dict(_local_codex_2021_now_growth_pullback_rebound_3x2_STRATEGY_SEMANTICS)
STRATEGY_SEMANTICS.update({"style": "breadth_thrust_moderate_leaders", "holding_period": "three trading days"})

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
    regular_market = pd.Series((breadth_thrust | opening_repricing).to_numpy(dtype=bool), index=dates["trade_date"])
    stress_market = pd.Series(selective_stress_market.to_numpy(dtype=bool), index=dates["trade_date"])
    regular = out["trade_date"].map(regular_market).fillna(False)
    stress = out["trade_date"].map(stress_market).fillna(False) & (out["ret_1"] >= 0.060) & (out["close_pos"] >= 0.70)
    return ((regular | stress) & moderate_leader).fillna(False)


def _compute_panel_features(panel: pd.DataFrame) -> pd.DataFrame:
    return _local_codex_2021_now_growth_pullback_rebound_3x2_compute_market_repair_features(panel)


def _compute_panel_signals(panel: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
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
    out["__panel_sell_raw__"] = sell_cond.fillna(False).to_numpy(dtype=bool, copy=False)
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
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)


__all__ = ["Strategy", "build_breadth_buy_condition"]

FEATURE_GRAPH = build_shared_panel_feature_graph(
    Strategy,
    graph_id="strategy_library.generated.codex_2021_now_breadth_thrust_leaders_3x2",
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
