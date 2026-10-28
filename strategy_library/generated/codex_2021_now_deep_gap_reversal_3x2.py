"""Deep opening-gap reversal during forced-selling market states."""

from __future__ import annotations

import numpy as _local_codex_2021_now_opening_gap_rejection_3x2_np
import numpy as _local_codex_2021_now_panel_utils_np
import pandas as _local_codex_2021_now_opening_gap_rejection_3x2_pd
import pandas as _local_codex_2021_now_panel_utils_pd
import pandas as pd

from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from core.dataframe_utils import normalize_columns as _local_codex_2021_now_panel_utils_normalize_columns
from core.dataframe_utils import parse_trade_date as _local_codex_2021_now_panel_utils_parse_trade_date
from core.dataframe_utils import (
    validate_required_columns as _local_codex_2021_now_panel_utils_validate_required_columns,
)
from strategies.api import PANEL_SORTED_ATTR as _local_codex_2021_now_panel_utils_PANEL_SORTED_ATTR
from strategies.api import (
    BaseStrategy,
    build_index_time_ok,
    build_shared_panel_feature_graph,
    compute_feature_batch,
    compute_signal_batch,
)
from strategies.api import build_board_time_ok as _build_board_time_ok

# Strategy-owned formulas; no cross-strategy imports or feature state.
_local_codex_2021_now_opening_gap_rejection_3x2_STRATEGY_SEMANTICS = {
    "strategy_type": "rule",
    "market": "A_share_growth_boards",
    "timeframe": "daily",
    "style": "opening_gap_rejection_mean_reversion",
    "holding_period": "five trading days",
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


def _local_codex_2021_now_opening_gap_rejection_3x2_safe_ratio(
    numerator: _local_codex_2021_now_opening_gap_rejection_3x2_pd.Series,
    denominator: _local_codex_2021_now_opening_gap_rejection_3x2_pd.Series,
) -> _local_codex_2021_now_opening_gap_rejection_3x2_pd.Series:
    ratio = numerator / denominator.replace(0.0, _local_codex_2021_now_opening_gap_rejection_3x2_np.nan)
    return ratio.replace(
        [
            _local_codex_2021_now_opening_gap_rejection_3x2_np.inf,
            -_local_codex_2021_now_opening_gap_rejection_3x2_np.inf,
        ],
        _local_codex_2021_now_opening_gap_rejection_3x2_np.nan,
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


def _local_codex_2021_now_opening_gap_rejection_3x2_compute_panel_formula_features(
    panel: _local_codex_2021_now_opening_gap_rejection_3x2_pd.DataFrame,
) -> _local_codex_2021_now_opening_gap_rejection_3x2_pd.DataFrame:
    out, source_marked_sorted = _local_codex_2021_now_panel_utils_prepare_panel(panel)
    grouped = out.groupby("stock_code", sort=False)
    open_ = out["open"]
    high = out["high"]
    low = out["low"]
    close = out["close"]
    volume = out["volume"]
    amount = out["amount"]
    prev_close = grouped["close"].shift(1)
    out["ret_1"] = _local_codex_2021_now_opening_gap_rejection_3x2_safe_ratio(close, prev_close) - 1.0
    out["ret_5"] = close / grouped["close"].shift(5) - 1.0
    out["ret_20"] = close / grouped["close"].shift(20) - 1.0
    out["gap_pct"] = _local_codex_2021_now_opening_gap_rejection_3x2_safe_ratio(open_, prev_close) - 1.0
    out["intraday_ret"] = _local_codex_2021_now_opening_gap_rejection_3x2_safe_ratio(close, open_) - 1.0
    candle_range = (high - low).replace(0.0, _local_codex_2021_now_opening_gap_rejection_3x2_np.nan)
    out["close_pos"] = _local_codex_2021_now_opening_gap_rejection_3x2_safe_ratio(close - low, candle_range)
    lower_shadow = _local_codex_2021_now_opening_gap_rejection_3x2_pd.concat([open_, close], axis=1).min(axis=1) - low
    out["lower_shadow_pct"] = _local_codex_2021_now_opening_gap_rejection_3x2_safe_ratio(
        lower_shadow.clip(lower=0.0), candle_range
    )
    shifted_volume = volume.groupby(out["stock_code"], sort=False).shift(1)
    shifted_amount = amount.groupby(out["stock_code"], sort=False).shift(1)
    out["volume_base_20"] = (
        shifted_volume.groupby(out["stock_code"], sort=False)
        .rolling(20, min_periods=20)
        .mean()
        .reset_index(level=0, drop=True)
    )
    out["amount_base_20"] = (
        shifted_amount.groupby(out["stock_code"], sort=False)
        .rolling(20, min_periods=20)
        .mean()
        .reset_index(level=0, drop=True)
    )
    out["volume_ratio"] = _local_codex_2021_now_opening_gap_rejection_3x2_safe_ratio(volume, out["volume_base_20"])
    out["candidate_priority"] = (
        (
            1.5 * out["intraday_ret"].clip(lower=-0.05, upper=0.2).fillna(0.0)
            - 0.8 * out["gap_pct"].clip(lower=-0.12, upper=0.05).fillna(0.0)
            + 0.4 * out["close_pos"].clip(lower=0.0, upper=1.0).fillna(0.0)
            + 0.2 * out["ret_20"].clip(lower=-0.3, upper=0.8).fillna(0.0)
        )
        .replace(
            [
                _local_codex_2021_now_opening_gap_rejection_3x2_np.inf,
                -_local_codex_2021_now_opening_gap_rejection_3x2_np.inf,
            ],
            _local_codex_2021_now_opening_gap_rejection_3x2_np.nan,
        )
        .fillna(-1000000000.0)
    )
    out["mf_volume_ratio"] = out["volume_ratio"]
    out["mf_ret_20"] = out["ret_20"]
    out["mf_ret_1"] = out["ret_1"]
    out["mf_is_limit_like"] = (out["ret_1"] > 0.095).fillna(False).astype(float)
    out["mf_gap"] = out["gap_pct"]
    out["mf_close_pos"] = out["close_pos"]
    out["mf_ret_5"] = out["ret_5"]
    return _local_codex_2021_now_panel_utils_restore_panel_order(out, source_marked_sorted=source_marked_sorted)


def _local_codex_2021_now_opening_gap_rejection_3x2_compute_opening_gap_features(
    df: _local_codex_2021_now_opening_gap_rejection_3x2_pd.DataFrame,
) -> _local_codex_2021_now_opening_gap_rejection_3x2_pd.DataFrame:
    return _local_codex_2021_now_opening_gap_rejection_3x2_compute_panel_formula_features(df)


prepare_panel = _local_codex_2021_now_panel_utils_prepare_panel
restore_panel_order = _local_codex_2021_now_panel_utils_restore_panel_order

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "name": "codex_2021_now_deep_gap_reversal_3x2",
    "hypothesis": "A 3%-8.5% opening gap-down that is forcefully rejected can produce a multi-day rebound when broad liquidity or turbulent oversold conditions indicate forced selling.",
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
    "expected_market_regimes": ["forced-selling liquidation", "deep opening dislocation", "oversold liquidity repair"],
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
            "source_col": "mf_volume_ratio",
            "output_col": "market_median_volume_ratio",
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
            "source_col": "mf_ret_1",
            "output_col": "market_ret_1_std",
            "method": "std",
            "ddof": 1,
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_is_limit_like",
            "output_col": "market_limit_ratio",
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
            "source_col": "mf_close_pos",
            "output_col": "market_median_close_pos",
            "method": "median",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_ret_5",
            "output_col": "market_median_ret_5",
            "method": "median",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
    ],
}

STRATEGY_SEMANTICS = dict(_local_codex_2021_now_opening_gap_rejection_3x2_STRATEGY_SEMANTICS)
STRATEGY_SEMANTICS.update({"style": "deep_opening_gap_reversal", "holding_period": "five trading days"})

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
        out.get("market_median_volume_ratio", pd.Series(float("nan"), index=out.index)), errors="coerce"
    )
    median_ret_20 = pd.to_numeric(
        out.get("market_median_ret_20", pd.Series(float("nan"), index=out.index)), errors="coerce"
    )
    ret_1_std = pd.to_numeric(out.get("market_ret_1_std", pd.Series(float("nan"), index=out.index)), errors="coerce")
    limit_ratio = pd.to_numeric(
        out.get("market_limit_ratio", pd.Series(float("nan"), index=out.index)), errors="coerce"
    )
    median_gap = pd.to_numeric(out.get("market_median_gap", pd.Series(float("nan"), index=out.index)), errors="coerce")
    median_close_pos = pd.to_numeric(
        out.get("market_median_close_pos", pd.Series(float("nan"), index=out.index)), errors="coerce"
    )
    median_ret_5 = pd.to_numeric(
        out.get("market_median_ret_5", pd.Series(float("nan"), index=out.index)), errors="coerce"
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
                ((close_pos_ma10_prior <= 0.52) & (gap_ma20_prior > 0.00))
                | ((close_pos_ma10_prior > 0.52) & (median_ret_5 <= 0.02))
            )
        )
    )
    return (active_volume | limit_cycle | turbulent_reversal).fillna(False)


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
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
    buy_cond = (_build_rounded_opening_gap_regime_signal(out) & deep_reversal).fillna(False)
    sell_cond = buy_cond.groupby(out["stock_code"], sort=False).shift(5, fill_value=False).fillna(False)
    out["__panel_buy_raw__"] = buy_cond.to_numpy(dtype=bool, copy=False)
    out["__panel_sell_raw__"] = sell_cond.to_numpy(dtype=bool, copy=False)
    result = restore_panel_order(out, source_marked_sorted=source_marked_sorted)
    buy_raw = result.pop("__panel_buy_raw__").astype(bool)
    sell_raw = result.pop("__panel_sell_raw__").astype(bool)
    return buy_raw, sell_raw, result


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    return _local_codex_2021_now_opening_gap_rejection_3x2_compute_opening_gap_features(df)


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
    graph_id="strategy_library.generated.codex_2021_now_deep_gap_reversal_3x2",
    input_names=("open", "high", "low", "close", "volume", "amount"),
    output_names=(
        "ret_1",
        "ret_5",
        "ret_20",
        "gap_pct",
        "intraday_ret",
        "close_pos",
        "lower_shadow_pct",
        "volume_base_20",
        "amount_base_20",
        "volume_ratio",
        "candidate_priority",
        "mf_volume_ratio",
        "mf_ret_20",
        "mf_ret_1",
        "mf_is_limit_like",
        "mf_gap",
        "mf_close_pos",
        "mf_ret_5",
    ),
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH
