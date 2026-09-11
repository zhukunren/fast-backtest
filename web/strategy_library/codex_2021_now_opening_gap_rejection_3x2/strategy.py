"""Opening-gap rejection strategy for STAR Market and ChiNext."""
from __future__ import annotations

import numpy as np
import pandas as pd

from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from core.dataframe_utils import normalize_columns, parse_trade_date, validate_required_columns
from strategies.api import PANEL_SORTED_ATTR
from strategies.api import BaseStrategy
from strategies.api import compute_feature_batch, compute_signal_batch
from web.strategy_features.profiles import (
    COMMON_2021_OPENING_OUTPUTS,
    make_standard_ohlcv_feature_graph,
)
from strategies.api import build_board_time_ok as _build_board_time_ok
from strategies.api import build_index_time_ok



_PANEL_ROW_ORDER = "__codex_panel_row_order__"


def prepare_panel(panel: pd.DataFrame) -> tuple[pd.DataFrame, bool]:
    """Normalize a complete panel and sort it for causal stock-local transforms."""
    if not isinstance(panel, pd.DataFrame):
        raise TypeError("panel must be a pandas DataFrame")
    source_marked_sorted = panel.attrs.get(PANEL_SORTED_ATTR) is True
    out = normalize_columns(panel.copy())
    out = parse_trade_date(out)
    validate_required_columns(out)
    if _PANEL_ROW_ORDER in out.columns:
        raise ValueError(f"panel column is reserved: {_PANEL_ROW_ORDER}")
    if "amount" not in out.columns:
        out["amount"] = out["close"] * out["volume"] / 1000.0
    out["stock_code"] = out["stock_code"].astype(str).str.strip().str.upper()
    out["amount"] = pd.to_numeric(out["amount"], errors="raise")
    duplicate_mask = out.duplicated(["stock_code", "trade_date"], keep=False)
    if bool(duplicate_mask.any()):
        sample = (
            out.loc[duplicate_mask, ["trade_date", "stock_code"]]
            .head(10)
            .to_dict(orient="records")
        )
        raise ValueError(f"panel has duplicate stock_code+trade_date rows: {sample}")
    out[_PANEL_ROW_ORDER] = np.arange(len(out), dtype="int64")
    out = out.sort_values(
        ["stock_code", "trade_date", _PANEL_ROW_ORDER],
        kind="mergesort",
    ).reset_index(drop=True)
    return out, source_marked_sorted

def restore_panel_order(out: pd.DataFrame, *, source_marked_sorted: bool) -> pd.DataFrame:
    """Restore the caller's row order while preserving the sorted marker contract."""
    result = (
        out.sort_values(_PANEL_ROW_ORDER, kind="mergesort")
        .drop(columns=[_PANEL_ROW_ORDER])
        .reset_index(drop=True)
    )
    if source_marked_sorted:
        result.attrs[PANEL_SORTED_ATTR] = True
    else:
        result.attrs.pop(PANEL_SORTED_ATTR, None)
    return result

def group_rolling_mean(grouped, column: str, window: int) -> pd.Series:
    return grouped[column].rolling(window, min_periods=window).mean().reset_index(level=0, drop=True)

def group_rolling_std(grouped, column: str, window: int) -> pd.Series:
    return grouped[column].rolling(window, min_periods=window).std().reset_index(level=0, drop=True)

def group_rolling_min(grouped, column: str, window: int) -> pd.Series:
    return grouped[column].rolling(window, min_periods=window).min().reset_index(level=0, drop=True)

def group_rolling_max(grouped, column: str, window: int) -> pd.Series:
    return grouped[column].rolling(window, min_periods=window).max().reset_index(level=0, drop=True)

def group_shifted_rolling(
    values: pd.Series,
    stock_codes: pd.Series,
    window: int,
    *,
    operation: str,
) -> pd.Series:
    shifted = values.groupby(stock_codes, sort=False).shift(1)
    grouped = shifted.groupby(stock_codes, sort=False)
    rolling = grouped.rolling(window, min_periods=window)
    result = getattr(rolling, operation)().reset_index(level=0, drop=True)
    return result

def date_level_frame(panel: pd.DataFrame, columns: tuple[str, ...]) -> pd.DataFrame:
    """Return one market row per date, ordered before any date-level rolling."""
    selected = panel.loc[:, ["trade_date", *columns]].drop_duplicates("trade_date", keep="first")
    return selected.sort_values("trade_date", kind="mergesort").reset_index(drop=True)


STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "name": "codex_2021_now_opening_gap_rejection_3x2",
    "hypothesis": (
        "Liquid growth-board stocks that reject a meaningful opening gap-down while "
        "finishing near the session high can mean-revert over several days when "
        "market-wide volume expansion or oversold turbulence confirms forced selling."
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
        "test_period": ["2025-01-01", "2026-07-28"],
        "canonical_engine": "legacy",
        "evidence_role": "same-period strategy research",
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

FEATURE_GRAPH = make_standard_ohlcv_feature_graph(
    kernel_id="codex_2021_now_opening_gap_native_features",
    output_names=COMMON_2021_OPENING_OUTPUTS,
    source_profile="opening",
    range_denominator="prev_close",
)

STRATEGY_SEMANTICS = {
    "strategy_type": "rule",
    "market": "A_share_growth_boards",
    "timeframe": "daily",
    "style": "opening_gap_rejection_mean_reversion",
    "holding_period": "five trading days",
}

STRATEGY_DESCRIPTION = {
    "entry": (
        "Selects liquid stocks that gap down 1%-8.5%, recover at least 2.5% "
        "intraday, and close near the session high with a daily return below 2%."
    ),
    "exit": "Exits five trading days after the gap-rejection signal.",
    "ranking": (
        "Prioritizes stronger intraday repair, deeper rejected gaps, high close "
        "location, and constructive medium-horizon context."
    ),
}
STRATEGY_LIMITS: dict[str, int] = {}


def _safe_ratio(numerator: pd.Series, denominator: pd.Series) -> pd.Series:
    ratio = numerator / denominator.replace(0.0, np.nan)
    return ratio.replace([np.inf, -np.inf], np.nan)


def _compute_panel_formula_features(panel: pd.DataFrame) -> pd.DataFrame:
    out, source_marked_sorted = prepare_panel(panel)
    grouped = out.groupby("stock_code", sort=False)
    open_ = out["open"]
    high = out["high"]
    low = out["low"]
    close = out["close"]
    volume = out["volume"]
    amount = out["amount"]
    prev_close = grouped["close"].shift(1)

    out["ret_1"] = _safe_ratio(close, prev_close) - 1.0
    out["ret_5"] = close / grouped["close"].shift(5) - 1.0
    out["ret_20"] = close / grouped["close"].shift(20) - 1.0
    out["gap_pct"] = _safe_ratio(open_, prev_close) - 1.0
    out["intraday_ret"] = _safe_ratio(close, open_) - 1.0

    candle_range = (high - low).replace(0.0, np.nan)
    out["close_pos"] = _safe_ratio(close - low, candle_range)
    lower_shadow = pd.concat([open_, close], axis=1).min(axis=1) - low
    out["lower_shadow_pct"] = _safe_ratio(lower_shadow.clip(lower=0.0), candle_range)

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
    out["volume_ratio"] = _safe_ratio(volume, out["volume_base_20"])
    out["candidate_priority"] = (
        1.50 * out["intraday_ret"].clip(lower=-0.05, upper=0.20).fillna(0.0)
        - 0.80 * out["gap_pct"].clip(lower=-0.12, upper=0.05).fillna(0.0)
        + 0.40 * out["close_pos"].clip(lower=0.0, upper=1.0).fillna(0.0)
        + 0.20 * out["ret_20"].clip(lower=-0.30, upper=0.80).fillna(0.0)
    ).replace([np.inf, -np.inf], np.nan).fillna(-1.0e9)
    out["mf_volume_ratio"] = out["volume_ratio"].to_numpy(copy=True)
    out["mf_ret_20"] = out["ret_20"].to_numpy(copy=True)
    out["mf_ret_1"] = out["ret_1"].to_numpy(copy=True)
    out["mf_is_limit_like"] = (out["ret_1"] > 0.095).fillna(False).astype(float)
    out["mf_gap"] = out["gap_pct"].to_numpy(copy=True)
    out["mf_close_pos"] = out["close_pos"].to_numpy(copy=True)
    out["mf_ret_5"] = out["ret_5"].to_numpy(copy=True)
    return restore_panel_order(out, source_marked_sorted=source_marked_sorted)


def _market_series(out: pd.DataFrame, name: str) -> pd.Series:
    return pd.to_numeric(
        out.get(name, pd.Series(np.nan, index=out.index)),
        errors="coerce",
    )


def build_opening_gap_regime_signal(out: pd.DataFrame) -> pd.Series:
    median_volume = _market_series(out, "market_median_volume_ratio")
    median_ret_20 = _market_series(out, "market_median_ret_20")
    ret_1_std = _market_series(out, "market_ret_1_std")
    limit_ratio = _market_series(out, "market_limit_ratio")
    median_gap = _market_series(out, "market_median_gap")
    median_close_pos = _market_series(out, "market_median_close_pos")
    median_ret_5 = _market_series(out, "market_median_ret_5")

    limit_ma20_prior = limit_ratio.shift(1).rolling(20, min_periods=20).mean()
    ret20_ma20_prior = median_ret_20.shift(1).rolling(20, min_periods=20).mean()
    volatility_ma5_prior = ret_1_std.shift(1).rolling(5, min_periods=5).mean()
    ret20_ma3_prior = median_ret_20.shift(1).rolling(3, min_periods=3).mean()
    close_pos_ma10_prior = (
        median_close_pos.shift(1).rolling(10, min_periods=10).mean()
    )
    gap_ma20_prior = median_gap.shift(1).rolling(20, min_periods=20).mean()

    active_volume = median_volume > 1.374124

    limit_cycle = (
        (median_volume <= 1.374124)
        & (limit_ma20_prior > 0.037792)
    )

    turbulent_base = (
        (median_volume <= 1.374124)
        & (limit_ma20_prior <= 0.037792)
        & (ret20_ma20_prior <= 0.105324)
        & (volatility_ma5_prior > 0.031407)
    )

    turbulent_reversal = turbulent_base & (
        (ret20_ma3_prior <= -0.117013)
        | (
            (ret20_ma3_prior > -0.117013)
            & (
                (
                    (close_pos_ma10_prior <= 0.520454)
                    & (gap_ma20_prior > 0.000017)
                )
                | (
                    (close_pos_ma10_prior > 0.520454)
                    & (median_ret_5 <= 0.018448)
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
        raise ValueError(f"opening gap signal stage is missing columns: {missing}")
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
    buy_cond = (build_opening_gap_regime_signal(out) & gap_rejection).fillna(False)
    sell_cond = buy_cond.groupby(out["stock_code"], sort=False).shift(5, fill_value=False).fillna(False)
    out["__panel_buy_raw__"] = buy_cond.to_numpy(dtype=bool, copy=False)
    out["__panel_sell_raw__"] = sell_cond.to_numpy(dtype=bool, copy=False)
    result = restore_panel_order(out, source_marked_sorted=source_marked_sorted)
    buy_raw = result.pop("__panel_buy_raw__").astype(bool)
    sell_raw = result.pop("__panel_sell_raw__").astype(bool)
    return buy_raw, sell_raw, result


def compute_opening_gap_features(df: pd.DataFrame) -> pd.DataFrame:
    return _compute_panel_formula_features(df)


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
    FEATURE_GRAPH = FEATURE_GRAPH
    USE_SHARED_FEATURE_PLAN = True
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS
    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(
            panel,
            compute_opening_gap_features,
            strategy_meta=self.STRATEGY_META,
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
    build_time_ok = staticmethod(build_time_ok)
    build_board_time_ok = staticmethod(build_board_time_ok)


__all__ = [
    "Strategy",
    "build_opening_gap_regime_signal",
    "compute_opening_gap_features",
]
