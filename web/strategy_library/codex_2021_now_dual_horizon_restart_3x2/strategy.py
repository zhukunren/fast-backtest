"""Dual-horizon leadership restart for growth boards."""
from __future__ import annotations

import numpy as np
import pandas as pd

from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from core.dataframe_utils import normalize_columns, parse_trade_date, validate_required_columns
from strategies.api import PANEL_SORTED_ATTR
from strategies.api import BaseStrategy
from strategies.api import compute_feature_batch, compute_signal_batch
from web.strategy_features.profiles import (
    COMMON_2021_OUTPUTS,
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


def _safe_ratio(numerator: pd.Series, denominator: pd.Series) -> pd.Series:
    ratio = numerator / denominator.replace(0.0, np.nan)
    return ratio.replace([np.inf, -np.inf], np.nan)

def _compute_panel_formula_features(panel: pd.DataFrame) -> pd.DataFrame:
    out, source_marked_sorted = prepare_panel(panel)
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
    out["ma5"] = group_rolling_mean(grouped, "close", 5)
    out["ma10"] = group_rolling_mean(grouped, "close", 10)
    out["ma20"] = group_rolling_mean(grouped, "close", 20)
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
    out["volume_ratio"] = _safe_ratio(volume, out["volume_base_20"])
    out["ma5_10"] = _safe_ratio(out["ma5"], out["ma10"]) - 1.0
    candle_range = (out["high"] - low).replace(0.0, np.nan)
    out["gap_pct"] = _safe_ratio(open_, prev_close) - 1.0
    out["intraday_ret"] = _safe_ratio(close, open_) - 1.0
    out["close_pos"] = _safe_ratio(close - low, candle_range)
    out["candidate_priority"] = out["ret_1"].replace(
        [np.inf, -np.inf], np.nan
    ).fillna(-1.0e9)
    return restore_panel_order(out, source_marked_sorted=source_marked_sorted)

def _market_series(out: pd.DataFrame, name: str) -> pd.Series:
    if name not in out.columns:
        return pd.Series(np.nan, index=out.index, dtype=float)
    dates = date_level_frame(out, (name,))
    values = pd.to_numeric(dates.set_index("trade_date")[name], errors="coerce")
    return out["trade_date"].map(values)

def build_market_repair_regime_signal(out: pd.DataFrame) -> pd.Series:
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

    deep_stress_repair = (
        (median_close_pos <= 0.914174)
        & (intraday_ma10_prior <= 0.005265)
        & (median_gap <= 0.008031)
        & (ret20_ma10_prior <= -0.119555)
    )
    opening_repricing = (
        (median_close_pos <= 0.914174)
        & (intraday_ma10_prior <= 0.005265)
        & (median_gap > 0.008031)
        & (pos_ma10_prior > 0.463505)
    )
    broad_strong_close = median_close_pos > 0.914174
    regime = (deep_stress_repair | opening_repricing | broad_strong_close).fillna(False)
    lookup = pd.Series(regime.to_numpy(dtype=bool), index=dates["trade_date"])
    return out["trade_date"].map(lookup).fillna(False)

def compute_market_repair_features(panel: pd.DataFrame) -> pd.DataFrame:
    out = _compute_panel_formula_features(panel)
    out["mf_is_up"] = (out["ret_1"] > 0.0).fillna(False).astype(float)
    out["mf_gap"] = out["gap_pct"].to_numpy(copy=True)
    out["mf_intraday_ret"] = out["intraday_ret"].to_numpy(copy=True)
    out["mf_ret_20"] = out["ret_20"].to_numpy(copy=True)
    out["mf_close_pos"] = out["close_pos"].to_numpy(copy=True)
    return out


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
    regular_market = pd.Series(
        (breadth_thrust | opening_repricing).to_numpy(dtype=bool),
        index=dates["trade_date"],
    )
    stress_market = pd.Series(
        selective_stress_market.to_numpy(dtype=bool),
        index=dates["trade_date"],
    )
    regular = out["trade_date"].map(regular_market).fillna(False)
    stress = (
        out["trade_date"].map(stress_market).fillna(False)
        & (out["ret_1"] >= 0.060)
        & (out["close_pos"] >= 0.70)
    )
    return ((regular | stress) & moderate_leader).fillna(False)


STRATEGY_META = {'strategy_contract_version': '2.0',
 'name': 'codex_2021_now_growth_pullback_rebound_3x2',
 'hypothesis': 'Moderate growth-board leaders can continue when market-wide opening gaps, intraday '
               'repair, close location, and lagged breadth identify a dislocation between recent '
               'stress and current demand.',
 'required_fields': ['trade_date',
                     'stock_code',
                     'open',
                     'high',
                     'low',
                     'close',
                     'volume',
                     'amount'],
 'price_columns': ['trade_date', 'stock_code', 'open', 'high', 'low', 'close', 'volume', 'amount'],
 'universe_assumption': {'source': 'config.backtest',
                         'locked': True,
                         'prefixes': ['300', '301', '688'],
                         'filters': {'exclude_bj': True, 'exclude_st': True}},
 'validation': {'train_period': ['2021-01-01', '2024-12-31'],
                'test_period': ['2025-01-01', '2026-07-27'],
                'canonical_engine': 'legacy',
                'evidence_role': 'same-period strategy research'},
 'expected_market_regimes': ['deeply oversold tape with muted recent intraday repair',
                             'broad opening repricing after stable participation',
                             'market-wide strong-close thrust without limit chasing'],
 'sort_spec': ['-candidate_priority'],
 'portfolio_num_j': 3,
 'portfolio_num_i': 2,
 'use_market_features': True,
 'market_rank_specs': [],
 'market_aggregate_specs': [{'source_col': 'mf_is_up',
                             'output_col': 'market_pos_ratio',
                             'agg': 'mean'},
                            {'source_col': 'mf_gap',
                             'output_col': 'market_median_gap',
                             'agg': 'median'},
                            {'source_col': 'mf_intraday_ret',
                             'output_col': 'market_median_intraday_ret',
                             'agg': 'median'},
                            {'source_col': 'mf_ret_20',
                             'output_col': 'market_median_ret_20',
                             'agg': 'median'},
                            {'source_col': 'mf_close_pos',
                             'output_col': 'market_median_close_pos',
                             'agg': 'median'}],
 'market_feature_passthrough_cols': [],
 'use_index_timing': False,
 'use_board_timing': False,
 'require_board_member': False,
 'board_index_codes': [],
 'risk_control': {'enable_nv': False, 'enable_dd': False}}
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

FEATURE_GRAPH = make_standard_ohlcv_feature_graph(
    kernel_id="codex_2021_now_dual_horizon_native_features",
    output_names=COMMON_2021_OUTPUTS,
)

STRATEGY_SEMANTICS = {'strategy_type': 'rule',
 'market': 'A_share_growth_boards',
 'timeframe': 'daily',
 'style': 'market_repair_dislocation',
 'holding_period': 'three trading days'}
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
    required = {
        "amount_base_20",
        "close_pos",
        "gap_pct",
        "ma20",
        "market_median_close_pos",
        "market_median_gap",
        "market_median_intraday_ret",
        "market_median_ret_20",
        "market_pos_ratio",
        "ret_1",
        "ret_10",
        "ret_20",
        "volume_ratio",
    }
    missing = sorted(required - set(df.columns), key=str.casefold)
    if missing:
        raise ValueError(f"dual horizon signal stage is missing columns: {missing}")
    out, source_marked_sorted = prepare_panel(df)
    breadth_buy = build_breadth_buy_condition(out)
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
    out["__panel_buy_raw__"] = buy_cond.to_numpy(dtype=bool, copy=False)
    out["__panel_sell_raw__"] = sell_cond.to_numpy(dtype=bool, copy=False)
    result = restore_panel_order(out, source_marked_sorted=source_marked_sorted)
    buy_raw = result.pop("__panel_buy_raw__").astype(bool)
    sell_raw = result.pop("__panel_sell_raw__").astype(bool)
    return buy_raw, sell_raw, result


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    return compute_market_repair_features(df)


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
            _compute_panel_features,
            strategy_meta=self.STRATEGY_META,
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
    build_time_ok = staticmethod(build_time_ok)
    build_board_time_ok = staticmethod(build_board_time_ok)
