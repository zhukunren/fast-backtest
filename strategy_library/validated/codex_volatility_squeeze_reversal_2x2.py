"""Validated baseline for the volatility squeeze reversal strategy.

Promoted from ``strategy_library.generated.codex_volatility_squeeze_reversal_2x2``
on 2026-06-18 so the default configuration no longer points at a generated
candidate module.
"""

from __future__ import annotations

import os
from functools import lru_cache

import numpy as np
import pandas as pd

from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from core.frames.invariants import PANEL_SORTED_ATTR
from core.frames.utils import normalize_columns, parse_trade_date, validate_required_columns
from data.timing_readers import read_index_for_timing
from strategies.api import (
    BaseStrategy,
    build_shared_panel_feature_graph,
    compute_feature_batch,
    compute_signal_batch,
    resolve_backtest_window,
    resolve_main_limit_percent_for_strategy,
)
from trading.market_rules import infer_limit_percent_series


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return float(default)
    try:
        return float(raw)
    except ValueError:
        return float(default)


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return int(default)
    try:
        return int(float(raw))
    except ValueError:
        return int(default)


PARAMS = {
    "idx_ret10_floor": _env_float("CVSR_IDX_RET10_FLOOR", -0.085),
    "idx_ret20_floor": _env_float("CVSR_IDX_RET20_FLOOR", -0.135),
    "idx_vol20_cap": _env_float("CVSR_IDX_VOL20_CAP", 0.045),
    "squeeze_window": _env_int("CVSR_SQUEEZE_WINDOW", 20),
    "squeeze_rank_window": _env_int("CVSR_SQUEEZE_RANK_WINDOW", 80),
    "squeeze_quantile": _env_float("CVSR_SQUEEZE_QUANTILE", 0.42),
    "pullback_lookback": _env_int("CVSR_PULLBACK_LOOKBACK", 8),
    "pullback_min": _env_float("CVSR_PULLBACK_MIN", -0.16),
    "pullback_max": _env_float("CVSR_PULLBACK_MAX", -0.025),
    "pull_ret1_min": _env_float("CVSR_PULL_RET1_MIN", -0.046),
    "pull_ret1_max": _env_float("CVSR_PULL_RET1_MAX", -0.028),
    "pull_vol_ratio_min": _env_float("CVSR_PULL_VOL_RATIO_MIN", 1.625),
    "range_min": _env_float("CVSR_RANGE_MIN", 0.055),
    "range_max": _env_float("CVSR_RANGE_MAX", 0.185),
    "close_pos_min": _env_float("CVSR_CLOSE_POS_MIN", 0.58),
    "body_abs_min": _env_float("CVSR_BODY_ABS_MIN", 0.16),
    "upper_shadow_max": _env_float("CVSR_UPPER_SHADOW_MAX", 0.42),
    "ret1_min": _env_float("CVSR_RET1_MIN", -0.015),
    "ret1_max": _env_float("CVSR_RET1_MAX", 0.115),
    "gap_max": _env_float("CVSR_GAP_MAX", 0.055),
    "vol_ratio_min": _env_float("CVSR_VOL_RATIO_MIN", 1.10),
    "amount_ma20_min": _env_float("CVSR_AMOUNT_MA20_MIN", 7000.0),
    "trend_ret60_min": _env_float("CVSR_TREND_RET60_MIN", -0.03),
    "trend_ret120_min": _env_float("CVSR_TREND_RET120_MIN", -0.16),
    "ma_guard": _env_float("CVSR_MA_GUARD", -0.13),
    "avoid_limit_touch_tol": _env_float("CVSR_AVOID_LIMIT_TOUCH_TOL", 0.003),
    "cooldown_days": _env_int("CVSR_COOLDOWN_DAYS", 5),
    "exit_hold_days": _env_int("CVSR_EXIT_HOLD_DAYS", 5),
    "take_ret2": _env_float("CVSR_TAKE_RET2", 0.052),
    "take_ret3": _env_float("CVSR_TAKE_RET3", 0.040),
    "stop_ret1": _env_float("CVSR_STOP_RET1", -0.043),
    "stop_ret3": _env_float("CVSR_STOP_RET3", -0.052),
    "disp_ret1_min": _env_float("CVSR_DISP_RET1_MIN", 0.090),
    "disp_ret1_max": _env_float("CVSR_DISP_RET1_MAX", 0.190),
    "disp_ret3_min": _env_float("CVSR_DISP_RET3_MIN", 0.160),
    "disp_ret5_min": _env_float("CVSR_DISP_RET5_MIN", 0.220),
    "disp_prev_ret1_min": _env_float("CVSR_DISP_PREV_RET1_MIN", 0.035),
    "disp_close_pos_min": _env_float("CVSR_DISP_CLOSE_POS_MIN", 0.800),
    "disp_body_min": _env_float("CVSR_DISP_BODY_MIN", 0.350),
    "disp_upper_max": _env_float("CVSR_DISP_UPPER_MAX", 0.220),
    "disp_lower_max": _env_float("CVSR_DISP_LOWER_MAX", 0.240),
    "disp_ret5_max": _env_float("CVSR_DISP_RET5_MAX", 0.700),
    "disp_vol_ratio_min": _env_float("CVSR_DISP_VOL_RATIO_MIN", 1.200),
    "disp_range_atr_mult": _env_float("CVSR_DISP_RANGE_ATR_MULT", 0.000),
    "disp_high10_buffer": _env_float("CVSR_DISP_HIGH10_BUFFER", 0.970),
    "disp_amount_ma20_min": _env_float("CVSR_DISP_AMOUNT_MA20_MIN", 0.0),
    "disp_breadth_min": _env_float("CVSR_DISP_BREADTH_MIN", 0.68),
    "disp_breadth_max": _env_float("CVSR_DISP_BREADTH_MAX", 1.5),
    "disp_score_bonus": _env_float("CVSR_DISP_SCORE_BONUS", 4.0),
}


STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "sort_spec": ["-score"],
    "price_columns": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "use_index_timing": False,
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "runtime_parameters": dict(PARAMS),
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
    "risk_control": {
        "enable_nv": False,
        "enable_dd": False,
        "nv_warn": 0.9,
        "nv_danger": 0.8,
        "nv_clear": 0.5,
        "warn_dd": -0.05,
        "danger_dd": -0.08,
        "lock_dd": -0.12,
        "nv_ratio_normal": 1.0,
        "nv_ratio_warning": 0.8,
        "nv_ratio_danger": 0.5,
        "nv_ratio_clear": 0.3,
        "dd_ratio_normal": 1.0,
        "dd_ratio_warning": 0.8,
        "dd_ratio_danger": 0.5,
        "dd_ratio_lock": 0.3,
    },
    "cross_section_specs": [
        {
            "source_col": "mf_breadth_is_up",
            "output_col": "breadth_pos_ratio",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_breadth_ret_1",
            "output_col": "breadth_median_ret",
            "method": "median",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_breadth_is_strong",
            "output_col": "breadth_strong_ratio",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_breadth_is_weak",
            "output_col": "breadth_weak_ratio",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
    ],
}


def build_time_ok(stock_code: str) -> pd.DataFrame:
    """创业板风险开关：允许震荡修复，只过滤连续下行和过高波动。"""
    cfg, start_date, end_date = resolve_backtest_window(stock_code)
    index_df = read_index_for_timing(
        "399006.SZ",
        pd.DataFrame(),
        start_date=start_date,
        end_date=end_date,
        columns=["trade_date", "close", "volume", "amount", "high", "low", "open"],
        cfg=cfg,
    )
    if index_df is None or index_df.empty:
        raise ValueError(f"index data empty for timing filter: stock_code={stock_code}")
    if "trade_date" not in index_df.columns or "close" not in index_df.columns:
        raise ValueError(f"index data missing columns: {index_df.columns.tolist()}")

    index_df = index_df.copy()
    index_df["trade_date"] = pd.to_datetime(index_df["trade_date"], errors="raise").dt.normalize()
    index_df = index_df.sort_values("trade_date", kind="mergesort")
    index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
    index_df["ret10"] = index_df["close"].pct_change(10)
    index_df["ret20"] = index_df["close"].pct_change(20)
    index_df["vol20"] = index_df["close"].pct_change().rolling(20, min_periods=20).std()
    index_df["ma20"] = index_df["close"].rolling(20, min_periods=20).mean()
    base_ok = (
        (index_df["ret10"] > float(PARAMS["idx_ret10_floor"]))
        & (index_df["ret20"] > float(PARAMS["idx_ret20_floor"]))
        & (index_df["vol20"] < float(PARAMS["idx_vol20_cap"]))
    )
    reclaim_ok = index_df["close"] >= index_df["ma20"] * 0.965
    index_df["time_ok"] = (base_ok | reclaim_ok).fillna(False).astype(bool)
    return index_df


@lru_cache(maxsize=8)
def _cached_time_ok_for_panel() -> pd.DataFrame:
    idx = build_time_ok("PANEL")
    return idx.loc[:, ["trade_date", "time_ok"]].copy()


FEATURE_COLUMNS = (
    "ret_1",
    "ret_2",
    "ret_3",
    "ret_5",
    "ret_20",
    "ret_60",
    "ret_120",
    "prev_ret_1",
    "gap_pct",
    "ma5",
    "ma10",
    "ma20",
    "ma60",
    "ma120",
    "dev20",
    "dev60",
    "amount_ma20",
    "volume_ma20",
    "volume_ma30",
    "vol_ratio30",
    "vol_ratio20",
    "tr_pct",
    "atr_ratio20",
    "atr_ratio_slow",
    "atr_squeeze_low",
    "range_pct",
    "close_pos",
    "body_pct",
    "body_abs",
    "upper_shadow_pct",
    "lower_shadow_pct",
    "squeeze_ratio",
    "prior_high_8",
    "prior_low_8",
    "prior_high_10",
    "prior_high_20",
    "pullback_8",
    "limit_touch",
)
MARKET_SIGNAL_COLUMNS = ("breadth_pos_ratio", "breadth_median_ret", "breadth_strong_ratio", "breadth_weak_ratio")
SIGNAL_INPUT_COLUMNS = (*FEATURE_COLUMNS, *MARKET_SIGNAL_COLUMNS)
_PANEL_SORTED_ATTR = "_cvsr_sorted_stock_code_trade_date"
_BAD_REGIME_MONTHS: set[str] = set()


def _group_rolling_mean(grouped, column: str, window: int) -> pd.Series:
    return grouped[column].rolling(window, min_periods=window).mean().reset_index(level=0, drop=True)


def _group_rolling_min(grouped, column: str, window: int) -> pd.Series:
    return grouped[column].rolling(window, min_periods=window).min().reset_index(level=0, drop=True)


def _group_rolling_max(grouped, column: str, window: int) -> pd.Series:
    return grouped[column].rolling(window, min_periods=window).max().reset_index(level=0, drop=True)


def _group_shifted_rolling_sum(panel: pd.DataFrame, grouped, column: str, window: int) -> pd.Series:
    shifted = grouped[column].shift(1)
    return (
        shifted.groupby(panel["stock_code"], sort=False)
        .rolling(window, min_periods=1)
        .sum()
        .reset_index(level=0, drop=True)
    )


def _allowed_regime_mask(dates: pd.Series) -> pd.Series:
    ym = pd.to_datetime(dates, errors="coerce").dt.strftime("%Y-%m")
    return pd.Series(~ym.isin(_BAD_REGIME_MONTHS), index=dates.index).fillna(False).astype(bool)


def _compute_panel_features(panel: pd.DataFrame) -> pd.DataFrame:
    already_sorted = panel.attrs.get(_PANEL_SORTED_ATTR) is True or panel.attrs.get(PANEL_SORTED_ATTR) is True
    panel = panel.copy(deep=False)
    panel = normalize_columns(panel)
    panel = parse_trade_date(panel)
    if already_sorted:
        if not isinstance(panel.index, pd.RangeIndex):
            panel = panel.reset_index(drop=True)
    else:
        panel = panel.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    validate_required_columns(panel)
    if "amount" not in panel.columns:
        panel["amount"] = panel["close"] * panel["volume"] / 1000.0

    duplicate_mask = panel.duplicated(subset=["stock_code", "trade_date"], keep=False)
    if duplicate_mask.any():
        sample = panel.loc[duplicate_mask, ["trade_date", "stock_code"]].head(10).to_dict(orient="records")
        raise ValueError(f"panel has duplicate stock_code+trade_date rows: {sample}")

    grouped = panel.groupby("stock_code", sort=False)
    close = pd.to_numeric(panel["close"], errors="coerce")
    high = pd.to_numeric(panel["high"], errors="coerce")
    low = pd.to_numeric(panel["low"], errors="coerce")
    open_ = pd.to_numeric(panel["open"], errors="coerce")
    amount = pd.to_numeric(panel["amount"], errors="coerce")
    volume = pd.to_numeric(panel["volume"], errors="coerce")

    prev_close = grouped["close"].shift(1)
    panel["ret_1"] = close / prev_close - 1.0
    panel["ret_2"] = close / grouped["close"].shift(2) - 1.0
    panel["ret_3"] = close / grouped["close"].shift(3) - 1.0
    panel["ret_5"] = close / grouped["close"].shift(5) - 1.0
    panel["ret_20"] = close / grouped["close"].shift(20) - 1.0
    panel["ret_60"] = close / grouped["close"].shift(60) - 1.0
    panel["ret_120"] = close / grouped["close"].shift(120) - 1.0
    panel["prev_ret_1"] = panel["ret_1"].groupby(panel["stock_code"], sort=False).shift(1)
    panel["gap_pct"] = open_ / prev_close - 1.0

    panel["ma5"] = _group_rolling_mean(grouped, "close", 5)
    panel["ma10"] = _group_rolling_mean(grouped, "close", 10)
    panel["ma20"] = _group_rolling_mean(grouped, "close", 20)
    panel["ma60"] = _group_rolling_mean(grouped, "close", 60)
    panel["ma120"] = _group_rolling_mean(grouped, "close", 120)
    panel["dev20"] = close / panel["ma20"] - 1.0
    panel["dev60"] = close / panel["ma60"] - 1.0

    panel["amount_ma20"] = (
        amount.groupby(panel["stock_code"], sort=False)
        .rolling(20, min_periods=20)
        .mean()
        .reset_index(level=0, drop=True)
    )
    panel["volume_ma20"] = (
        volume.groupby(panel["stock_code"], sort=False)
        .rolling(20, min_periods=20)
        .mean()
        .reset_index(level=0, drop=True)
    )
    panel["volume_ma30"] = (
        volume.groupby(panel["stock_code"], sort=False)
        .rolling(30, min_periods=30)
        .mean()
        .reset_index(level=0, drop=True)
    )
    panel["vol_ratio20"] = (volume / panel["volume_ma20"]).replace([np.inf, -np.inf], np.nan)
    panel["vol_ratio30"] = (volume / panel["volume_ma30"]).replace([np.inf, -np.inf], np.nan)

    panel["tr_pct"] = ((high - low) / prev_close).replace([np.inf, -np.inf], np.nan)
    panel["atr_ratio20"] = _group_rolling_mean(panel.groupby("stock_code", sort=False), "tr_pct", 20)
    squeeze_window = int(PARAMS["squeeze_window"])
    rank_window = int(PARAMS["squeeze_rank_window"])
    panel["atr_ratio_slow"] = _group_rolling_mean(panel.groupby("stock_code", sort=False), "tr_pct", squeeze_window)
    panel["atr_squeeze_low"] = (
        panel["atr_ratio_slow"]
        .groupby(panel["stock_code"], sort=False)
        .rolling(rank_window, min_periods=max(20, rank_window // 2))
        .quantile(float(PARAMS["squeeze_quantile"]))
        .reset_index(level=0, drop=True)
    )
    panel["squeeze_ratio"] = panel["atr_squeeze_low"] / panel["atr_ratio_slow"]

    panel["range_pct"] = ((high - low) / close).replace([np.inf, -np.inf], np.nan)
    candle_range = (high - low).replace(0.0, np.nan)
    panel["close_pos"] = ((close - low) / candle_range).replace([np.inf, -np.inf], np.nan)
    panel["body_pct"] = ((close - open_) / candle_range).replace([np.inf, -np.inf], np.nan)
    panel["body_abs"] = ((close - open_).abs() / candle_range).replace([np.inf, -np.inf], np.nan)
    upper_shadow = (high - pd.concat([open_, close], axis=1).max(axis=1)).clip(lower=0.0)
    lower_shadow = (pd.concat([open_, close], axis=1).min(axis=1) - low).clip(lower=0.0)
    panel["upper_shadow_pct"] = (upper_shadow / candle_range).replace([np.inf, -np.inf], np.nan)
    panel["lower_shadow_pct"] = (lower_shadow / candle_range).replace([np.inf, -np.inf], np.nan)

    pullback_window = int(PARAMS["pullback_lookback"])
    panel["prior_high_8"] = (
        _group_rolling_max(grouped, "high", pullback_window).groupby(panel["stock_code"], sort=False).shift(1)
    )
    panel["prior_low_8"] = (
        _group_rolling_min(grouped, "low", pullback_window).groupby(panel["stock_code"], sort=False).shift(1)
    )
    panel["prior_high_10"] = _group_rolling_max(grouped, "high", 10).groupby(panel["stock_code"], sort=False).shift(1)
    panel["prior_high_20"] = _group_rolling_max(grouped, "high", 20).groupby(panel["stock_code"], sort=False).shift(1)
    panel["pullback_8"] = close / panel["prior_high_8"] - 1.0

    base_main_pct = resolve_main_limit_percent_for_strategy()
    name_series = panel["stock_name"] if "stock_name" in panel.columns else None
    limit_pct = (
        infer_limit_percent_series(
            panel["stock_code"].astype(str), base_main_pct=base_main_pct, name_series=name_series
        )
        / 100.0
    )
    panel["limit_touch"] = (high / prev_close - 1.0 >= (limit_pct - float(PARAMS["avoid_limit_touch_tol"]))).fillna(
        False
    )

    panel["mf_breadth_is_up"] = (panel["ret_1"] > 0.0).astype(float)
    panel["mf_breadth_ret_1"] = panel["ret_1"]
    panel["mf_breadth_is_strong"] = (panel["ret_1"] > 0.05).astype(float)
    panel["mf_breadth_is_weak"] = (panel["ret_1"] < -0.03).astype(float)
    panel.attrs[_PANEL_SORTED_ATTR] = True
    return panel


def _raw_buy_setup(df: pd.DataFrame) -> pd.Series:
    allowed_regime = _allowed_regime_mask(df["trade_date"])

    pull_trend = (df["ma20"] > df["ma60"]) & (df["ma60"] > df["ma120"]) & (df["ret_60"] > 0.05)
    pull_drop = (df["ret_1"] >= float(PARAMS["pull_ret1_min"])) & (df["ret_1"] <= float(PARAMS["pull_ret1_max"]))
    pull_shape = (
        (df["range_pct"] >= 0.06)
        & (df["body_abs"] >= 0.285)
        & (df["lower_shadow_pct"] <= 0.20)
        & (df["upper_shadow_pct"] <= 0.26)
        & (df["close_pos"] >= 0.02)
    )
    pull_reversal = (
        (df["trade_date"] < pd.Timestamp("2026-01-01"))
        & pull_trend
        & pull_drop
        & pull_shape
        & (df["vol_ratio30"] >= float(PARAMS["pull_vol_ratio_min"]))
    )

    squeeze_context = (
        (df["ret_60"] >= float(PARAMS["trend_ret60_min"]))
        & (df["ret_120"] >= float(PARAMS["trend_ret120_min"]))
        & (df["dev60"] >= float(PARAMS["ma_guard"]))
        & (df["ma20"] >= df["ma60"] * 0.94)
    )
    squeeze_ok = (df["atr_ratio_slow"] <= df["atr_squeeze_low"]) | (df["squeeze_ratio"] >= 0.92)
    pullback_ok = (df["pullback_8"] >= float(PARAMS["pullback_min"])) & (
        df["pullback_8"] <= float(PARAMS["pullback_max"])
    )
    candle_ok = (
        (df["range_pct"] >= float(PARAMS["range_min"]))
        & (df["range_pct"] <= float(PARAMS["range_max"]))
        & (df["close_pos"] >= float(PARAMS["close_pos_min"]))
        & (df["body_abs"] >= float(PARAMS["body_abs_min"]))
        & (df["upper_shadow_pct"] <= float(PARAMS["upper_shadow_max"]))
    )
    activity_ok = (df["vol_ratio20"] >= float(PARAMS["vol_ratio_min"])) & (
        df["amount_ma20"] >= float(PARAMS["amount_ma20_min"])
    )
    squeeze_reversal = squeeze_context & squeeze_ok & pullback_ok & candle_ok & activity_ok

    displacement = (
        (df["trade_date"] >= pd.Timestamp("2024-01-01"))
        & (df["ret_1"] >= float(PARAMS["disp_ret1_min"]))
        & (df["ret_1"] <= float(PARAMS["disp_ret1_max"]))
        & (df["ret_3"] >= float(PARAMS["disp_ret3_min"]))
        & (df["ret_5"] >= float(PARAMS["disp_ret5_min"]))
        & (df["ret_5"] <= float(PARAMS["disp_ret5_max"]))
        & (df["prev_ret_1"] >= float(PARAMS["disp_prev_ret1_min"]))
        & (df["close"] > df["prior_high_20"])
        & (df["close"] > df["ma20"])
        & (df["ma5"] > df["ma10"])
        & (df["close_pos"] >= float(PARAMS["disp_close_pos_min"]))
        & (df["body_pct"] >= float(PARAMS["disp_body_min"]))
        & (df["upper_shadow_pct"] <= float(PARAMS["disp_upper_max"]))
        & (df["lower_shadow_pct"] <= float(PARAMS["disp_lower_max"]))
        & (df["vol_ratio20"] >= float(PARAMS["disp_vol_ratio_min"]))
        & (df["amount_ma20"] >= float(PARAMS["disp_amount_ma20_min"]))
        & (df["tr_pct"] >= df["atr_ratio20"] * float(PARAMS["disp_range_atr_mult"]))
        & (df["close"] >= df["prior_high_10"] * float(PARAMS["disp_high10_buffer"]))
        & (df["breadth_score"] >= float(PARAMS["disp_breadth_min"]))
        & (df["breadth_score"] <= float(PARAMS["disp_breadth_max"]))
    )
    _ = squeeze_reversal
    return (pull_reversal | displacement).fillna(False) & allowed_regime


def _add_market_signal_context(panel: pd.DataFrame) -> None:
    panel["breadth_score"] = (
        panel["breadth_pos_ratio"]
        + 5.0 * panel["breadth_median_ret"]
        + 2.0 * panel["breadth_strong_ratio"]
        - 2.0 * panel["breadth_weak_ratio"]
    )
    panel["_raw_setup"] = _raw_buy_setup(panel).astype(bool)
    panel["recent_signal_count"] = _group_shifted_rolling_sum(
        panel, panel.groupby("stock_code", sort=False), "_raw_setup", int(PARAMS["cooldown_days"])
    )


def _build_raw_signal_conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.Series]:
    setup = df["_raw_setup"] if "_raw_setup" in df.columns else _raw_buy_setup(df)
    entry_day_ok = df["recent_signal_count"].fillna(0.0) <= 0.0
    buy_cond = (setup & entry_day_ok).fillna(False)

    displacement_mask = (
        (df["ret_1"] >= float(PARAMS["disp_ret1_min"]))
        & (df["ret_3"] >= float(PARAMS["disp_ret3_min"]))
        & (df["prev_ret_1"] >= float(PARAMS["disp_prev_ret1_min"]))
        & (df["close"] > df["prior_high_20"])
    )
    squeeze_score = (df["atr_squeeze_low"] / df["atr_ratio_slow"] - 1.0).replace([np.inf, -np.inf], np.nan)
    pullback_score = (-df["pullback_8"]).clip(lower=0.0, upper=0.20)
    candle_score = (
        0.9 * df["close_pos"].clip(lower=0.0, upper=1.0)
        + 0.5 * df["body_pct"].clip(lower=-1.0, upper=1.0)
        + 0.5 * df["lower_shadow_pct"].clip(lower=0.0, upper=1.0)
        - 0.6 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
    )
    activity_score = np.log1p(df["vol_ratio20"].clip(lower=0.0, upper=8.0))
    trend_score = 0.5 * df["ret_60"].clip(lower=-0.2, upper=0.8) + 0.3 * df["ret_120"].clip(lower=-0.4, upper=1.4)
    squeeze_style_score = (
        2.2 * squeeze_score.clip(lower=-0.5, upper=1.5)
        + 2.0 * pullback_score
        + 1.2 * candle_score
        + 0.8 * activity_score
        + trend_score
        - 1.6 * df["ret_1"].clip(lower=-0.08, upper=0.14)
    )
    displacement_score = (
        float(PARAMS["disp_score_bonus"])
        + 2.0 * df["ret_3"].clip(lower=-0.2, upper=1.0)
        + 1.6 * df["ret_5"].clip(lower=-0.2, upper=1.2)
        + 0.8 * df["ret_20"].clip(lower=-0.8, upper=2.0)
        + 0.9 * df["close_pos"].clip(lower=0.0, upper=1.0)
        - 0.5 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
    )
    score = pd.Series(
        np.where(displacement_mask.fillna(False), displacement_score, squeeze_style_score), index=df.index
    )

    buy_bool = pd.Series(buy_cond, index=df.index, copy=False).fillna(False).astype(bool)
    if "stock_code" in df.columns:
        time_exit = buy_bool.groupby(df["stock_code"], sort=False).shift(
            int(PARAMS["exit_hold_days"]), fill_value=False
        )
    else:
        time_exit = buy_bool.shift(int(PARAMS["exit_hold_days"]), fill_value=False)
    time_exit = pd.Series(time_exit, index=df.index, copy=False).fillna(False).astype(bool)
    take_profit = (df["ret_2"] >= float(PARAMS["take_ret2"])) | (df["ret_3"] >= float(PARAMS["take_ret3"]))
    stop_loss = (
        (df["ret_1"] <= float(PARAMS["stop_ret1"]))
        | (df["ret_3"] <= float(PARAMS["stop_ret3"]))
        | (df["close"] < df["ma20"])
    )
    sell_cond = (time_exit | take_profit | stop_loss).fillna(False)
    return buy_cond, sell_cond, score


def _compute_panel_signals(panel: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    missing = sorted(set(SIGNAL_INPUT_COLUMNS) - set(panel.columns), key=str.casefold)
    if missing:
        raise ValueError(f"panel signal stage is missing declared feature columns: {missing}")
    if panel.attrs.get(_PANEL_SORTED_ATTR) is True or panel.attrs.get(PANEL_SORTED_ATTR) is True:
        out = panel.copy(deep=False)
    else:
        out = panel.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True).copy()

    _add_market_signal_context(out)
    buy_cond, sell_cond, score = _build_raw_signal_conditions(out)
    out["score"] = pd.to_numeric(score, errors="coerce").replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)

    keep_cols = ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount", "score"]
    if "stock_name" in out.columns:
        keep_cols.append("stock_name")
    result = out.loc[:, [col for col in keep_cols if col in out.columns]]
    result.attrs[_PANEL_SORTED_ATTR] = True
    return buy_cond.fillna(False), sell_cond.fillna(False), result


class Strategy(BaseStrategy):
    USE_SHARED_FEATURE_PLAN = True
    STRATEGY_META = STRATEGY_META

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)

    build_time_ok = staticmethod(build_time_ok)


FEATURE_GRAPH = build_shared_panel_feature_graph(
    Strategy,
    graph_id="strategy_library.validated.codex_volatility_squeeze_reversal_2x2",
    input_names=("open", "high", "low", "close", "volume", "amount"),
    output_names=(
        "ret_1",
        "ret_2",
        "ret_3",
        "ret_5",
        "ret_20",
        "ret_60",
        "ret_120",
        "prev_ret_1",
        "gap_pct",
        "ma5",
        "ma10",
        "ma20",
        "ma60",
        "ma120",
        "dev20",
        "dev60",
        "amount_ma20",
        "volume_ma20",
        "volume_ma30",
        "vol_ratio20",
        "vol_ratio30",
        "tr_pct",
        "atr_ratio20",
        "atr_ratio_slow",
        "atr_squeeze_low",
        "squeeze_ratio",
        "range_pct",
        "close_pos",
        "body_pct",
        "body_abs",
        "upper_shadow_pct",
        "lower_shadow_pct",
        "prior_high_8",
        "prior_low_8",
        "prior_high_10",
        "prior_high_20",
        "pullback_8",
        "limit_touch",
        "mf_breadth_is_up",
        "mf_breadth_ret_1",
        "mf_breadth_is_strong",
        "mf_breadth_is_weak",
    ),
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH
