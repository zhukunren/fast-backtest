"""Validated baseline for the volatility squeeze reversal strategy.

Promoted from ``strategy_library.generated.codex_volatility_squeeze_reversal_2x2``
on 2026-06-18 so the default configuration no longer points at a generated
candidate module.
"""

from __future__ import annotations

from functools import lru_cache
import os

import numpy as np
import pandas as pd

from core.constants import (
    DIRECTION_BUY,
    DIRECTION_NONE,
    DIRECTION_SELL,
    RISK_COL_NEXT_UP_LIMIT_OK,
    SIGNAL_COL_BUY,
    SIGNAL_COL_BUY_RAW,
    SIGNAL_COL_DIRECTION,
    SIGNAL_COL_SELL,
    SIGNAL_COL_SELL_RAW,
)
from core.dataframe_utils import (
    normalize_columns,
    parse_trade_date,
    validate_no_duplicate_dates,
    validate_required_columns,
)
from core.market_timing import apply_timing_filter, create_index_timing_cache
from data.timing_readers import read_board_index_for_timing, read_index_for_timing
from strategies.factory import create_strategy_class
from strategies.templates.guardrails import apply_guardrails
from strategy_library._timing_helpers import (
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


def build_board_time_ok(board_code: str) -> pd.DataFrame:
    """保留模板要求的板块择时接口；当前策略不启用板块择时。"""
    board_code = str(board_code or "").strip()
    if not board_code:
        raise ValueError("board_code is required")
    cfg, start_date, end_date = resolve_backtest_window(board_code)
    idx_df = read_board_index_for_timing(
        board_code,
        pd.DataFrame(),
        start_date=start_date,
        end_date=end_date,
        columns=["trade_date", "close", "volume", "open", "high", "low"],
        cfg=cfg,
    )
    if idx_df is None or idx_df.empty:
        raise ValueError(f"board index data empty: {board_code}")
    idx_df = idx_df.copy()
    idx_df["trade_date"] = pd.to_datetime(idx_df["trade_date"], errors="raise").dt.normalize()
    idx_df = idx_df.sort_values("trade_date", kind="mergesort")
    idx_df["close"] = pd.to_numeric(idx_df["close"], errors="raise")
    idx_df["ma20"] = idx_df["close"].rolling(20, min_periods=20).mean()
    idx_df["ma60"] = idx_df["close"].rolling(60, min_periods=60).mean()
    idx_df["board_time_ok"] = ((idx_df["close"] > idx_df["ma20"]) & (idx_df["ma20"] > idx_df["ma60"]))
    idx_df["time_ok"] = idx_df["board_time_ok"].fillna(False).astype(bool)
    return idx_df[["trade_date", "time_ok", "board_time_ok"]]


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
    "vol_ratio30",
    "vol_ratio20",
    "atr_ratio20",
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
    "recent_signal_count",
    "limit_touch",
    "breadth_pos_ratio",
    "breadth_median_ret",
    "breadth_score",
)
_PANEL_SORTED_ATTR = "_cvsr_sorted_stock_code_trade_date"
_BAD_REGIME_MONTHS: set[str] = set()


def _group_rolling_mean(grouped, column: str, window: int) -> pd.Series:
    return grouped[column].rolling(window, min_periods=window).mean().reset_index(level=0, drop=True)


def _group_rolling_min(grouped, column: str, window: int) -> pd.Series:
    return grouped[column].rolling(window, min_periods=window).min().reset_index(level=0, drop=True)


def _group_rolling_max(grouped, column: str, window: int) -> pd.Series:
    return grouped[column].rolling(window, min_periods=window).max().reset_index(level=0, drop=True)


def _group_rolling_std(grouped, column: str, window: int) -> pd.Series:
    return grouped[column].rolling(window, min_periods=window).std().reset_index(level=0, drop=True)


def _group_shifted_rolling_sum(panel: pd.DataFrame, grouped, column: str, window: int) -> pd.Series:
    shifted = grouped[column].shift(1)
    return shifted.groupby(panel["stock_code"], sort=False).rolling(window, min_periods=1).sum().reset_index(level=0, drop=True)


def _prepare_frame(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df = normalize_columns(df)
    df = parse_trade_date(df)
    df = df.sort_values(by="trade_date", kind="mergesort").reset_index(drop=True)
    validate_no_duplicate_dates(df)
    validate_required_columns(df)
    return df


def _allowed_regime_mask(dates: pd.Series) -> pd.Series:
    ym = pd.to_datetime(dates, errors="coerce").dt.strftime("%Y-%m")
    return pd.Series(~ym.isin(_BAD_REGIME_MONTHS), index=dates.index).fillna(False).astype(bool)


def build_panel_features(panel: pd.DataFrame) -> pd.DataFrame:
    already_sorted = panel.attrs.get(_PANEL_SORTED_ATTR) is True
    panel = panel.copy()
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

    panel["amount_ma20"] = amount.groupby(panel["stock_code"], sort=False).rolling(20, min_periods=20).mean().reset_index(level=0, drop=True)
    panel["volume_ma20"] = volume.groupby(panel["stock_code"], sort=False).rolling(20, min_periods=20).mean().reset_index(level=0, drop=True)
    panel["volume_ma30"] = volume.groupby(panel["stock_code"], sort=False).rolling(30, min_periods=30).mean().reset_index(level=0, drop=True)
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
    panel["prior_high_8"] = _group_rolling_max(grouped, "high", pullback_window).groupby(panel["stock_code"], sort=False).shift(1)
    panel["prior_low_8"] = _group_rolling_min(grouped, "low", pullback_window).groupby(panel["stock_code"], sort=False).shift(1)
    panel["prior_high_10"] = _group_rolling_max(grouped, "high", 10).groupby(panel["stock_code"], sort=False).shift(1)
    panel["prior_high_20"] = _group_rolling_max(grouped, "high", 20).groupby(panel["stock_code"], sort=False).shift(1)
    panel["pullback_8"] = close / panel["prior_high_8"] - 1.0

    base_main_pct = resolve_main_limit_percent_for_strategy()
    name_series = panel["stock_name"] if "stock_name" in panel.columns else None
    limit_pct = infer_limit_percent_series(
        panel["stock_code"].astype(str),
        base_main_pct=base_main_pct,
        name_series=name_series,
    ) / 100.0
    panel["limit_touch"] = (high / prev_close - 1.0 >= (limit_pct - float(PARAMS["avoid_limit_touch_tol"]))).fillna(False)

    breadth = panel.groupby("trade_date", sort=False)["ret_1"].agg(
        breadth_pos_ratio=lambda x: float((x > 0).mean()),
        breadth_median_ret="median",
        breadth_strong_ratio=lambda x: float((x > 0.05).mean()),
        breadth_weak_ratio=lambda x: float((x < -0.03).mean()),
    )
    panel = panel.merge(breadth.reset_index(), on="trade_date", how="left", sort=False)
    panel["breadth_score"] = (
        panel["breadth_pos_ratio"]
        + 5.0 * panel["breadth_median_ret"]
        + 2.0 * panel["breadth_strong_ratio"]
        - 2.0 * panel["breadth_weak_ratio"]
    )
    raw_setup = _raw_buy_setup(panel)
    panel["_raw_setup"] = raw_setup.astype(bool)
    panel["recent_signal_count"] = _group_shifted_rolling_sum(
        panel,
        panel.groupby("stock_code", sort=False),
        "_raw_setup",
        int(PARAMS["cooldown_days"]),
    )
    panel.attrs[_PANEL_SORTED_ATTR] = True
    return panel


def _ensure_features(df: pd.DataFrame) -> pd.DataFrame:
    if all(col in df.columns for col in FEATURE_COLUMNS):
        return df
    panel = build_panel_features(df)
    return panel


def _raw_buy_setup(df: pd.DataFrame) -> pd.Series:
    allowed_regime = _allowed_regime_mask(df["trade_date"])

    pull_trend = (
        (df["ma20"] > df["ma60"])
        & (df["ma60"] > df["ma120"])
        & (df["ret_60"] > 0.05)
    )
    pull_drop = (
        (df["ret_1"] >= float(PARAMS["pull_ret1_min"]))
        & (df["ret_1"] <= float(PARAMS["pull_ret1_max"]))
    )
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
    pullback_ok = (
        (df["pullback_8"] >= float(PARAMS["pullback_min"]))
        & (df["pullback_8"] <= float(PARAMS["pullback_max"]))
    )
    candle_ok = (
        (df["range_pct"] >= float(PARAMS["range_min"]))
        & (df["range_pct"] <= float(PARAMS["range_max"]))
        & (df["close_pos"] >= float(PARAMS["close_pos_min"]))
        & (df["body_abs"] >= float(PARAMS["body_abs_min"]))
        & (df["upper_shadow_pct"] <= float(PARAMS["upper_shadow_max"]))
    )
    activity_ok = (
        (df["vol_ratio20"] >= float(PARAMS["vol_ratio_min"]))
        & (df["amount_ma20"] >= float(PARAMS["amount_ma20_min"]))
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


def _build_raw_signal_conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.Series]:
    setup = df["_raw_setup"] if "_raw_setup" in df.columns else _raw_buy_setup(df)
    entry_day_ok = (
        df["recent_signal_count"].fillna(0.0) <= 0.0
    )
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
        np.where(displacement_mask.fillna(False), displacement_score, squeeze_style_score),
        index=df.index,
    )

    buy_bool = pd.Series(buy_cond, index=df.index, copy=False).fillna(False).astype(bool)
    if "stock_code" in df.columns:
        time_exit = buy_bool.groupby(df["stock_code"], sort=False).shift(
            int(PARAMS["exit_hold_days"]),
            fill_value=False,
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


def _next_open_array(out: pd.DataFrame) -> np.ndarray:
    next_open = np.full(len(out), np.nan, dtype="float64")
    open_arr = pd.to_numeric(out["open"], errors="coerce").to_numpy(dtype="float64", copy=False)
    for positions in out.groupby("stock_code", sort=False).indices.values():
        idx = np.asarray(positions, dtype=np.intp)
        if len(idx) > 1:
            next_open[idx[:-1]] = open_arr[idx[1:]]
    return next_open


def _finalize_signals(out: pd.DataFrame, buy_cond: pd.Series, sell_cond: pd.Series) -> pd.DataFrame:
    buy_raw = pd.Series(buy_cond, index=out.index, copy=False).fillna(False).to_numpy(dtype=bool, copy=False)
    sell_raw = pd.Series(sell_cond, index=out.index, copy=False).fillna(False).to_numpy(dtype=bool, copy=False)
    next_open = _next_open_array(out)
    close_arr = out["close"].to_numpy(dtype="float64", copy=True)
    close_arr[close_arr == 0.0] = np.nan
    next_open_chg_pct = (next_open / close_arr - 1.0) * 100.0
    name_series = out["stock_name"] if "stock_name" in out.columns else None
    limit_pct = infer_limit_percent_series(
        out["stock_code"].astype(str),
        base_main_pct=resolve_main_limit_percent_for_strategy(),
        name_series=name_series,
    ).to_numpy(dtype="float64", copy=False)
    next_up_limit_ok = next_open_chg_pct < limit_pct
    buy_trade = np.logical_and(buy_raw, next_up_limit_ok)

    out[RISK_COL_NEXT_UP_LIMIT_OK] = next_up_limit_ok
    out[SIGNAL_COL_BUY_RAW] = buy_raw
    out[SIGNAL_COL_SELL_RAW] = sell_raw
    out[SIGNAL_COL_BUY] = buy_trade
    out[SIGNAL_COL_SELL] = sell_raw
    direction_arr = np.full(len(out), DIRECTION_NONE, dtype=object)
    direction_arr[buy_trade] = DIRECTION_BUY
    direction_arr[sell_raw] = DIRECTION_SELL
    out[SIGNAL_COL_DIRECTION] = direction_arr
    return out


def _merge_panel_time_ok(out: pd.DataFrame) -> pd.DataFrame:
    if not bool(STRATEGY_META.get("use_index_timing", False)):
        return out
    time_df = _cached_time_ok_for_panel()
    if time_df.empty:
        out["time_ok"] = False
        return out
    merged = out.merge(time_df, on="trade_date", how="left", sort=False)
    merged["time_ok"] = merged["time_ok"].fillna(False).astype(bool)
    return merged


def build_panel_signals(panel: pd.DataFrame) -> pd.DataFrame:
    if not all(col in panel.columns for col in FEATURE_COLUMNS):
        panel = build_panel_features(panel)
    if panel.attrs.get(_PANEL_SORTED_ATTR) is True:
        out = panel.copy()
    else:
        out = panel.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True).copy()

    buy_cond, sell_cond, score = _build_raw_signal_conditions(out)
    out["score"] = pd.to_numeric(score, errors="coerce").replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
    out = _finalize_signals(out, buy_cond, sell_cond)
    out = _merge_panel_time_ok(out)

    keep_cols = [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
        "score",
        "time_ok",
        RISK_COL_NEXT_UP_LIMIT_OK,
        SIGNAL_COL_BUY_RAW,
        SIGNAL_COL_SELL_RAW,
        SIGNAL_COL_BUY,
        SIGNAL_COL_SELL,
        SIGNAL_COL_DIRECTION,
    ]
    if "stock_name" in out.columns:
        keep_cols.append("stock_name")
    result = out.loc[:, [col for col in keep_cols if col in out.columns]]
    result.attrs[_PANEL_SORTED_ATTR] = True
    return result


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    """动态宽度过滤的低波动压缩回摆策略；所有 rolling/shift 均在 trade_date 排序后计算。"""
    df = df.copy()
    df = _prepare_frame(df)
    df = _ensure_features(df)

    apply_timing_filter(
        df,
        build_time_ok=build_time_ok,
        use_index_timing=bool(STRATEGY_META.get("use_index_timing", False)),
        apply_filter=False,
        timing_cache=create_index_timing_cache(),
        cache_key_scope=("trade_function", "trade_function", 0),
    )

    buy_cond, sell_cond, score = _build_raw_signal_conditions(df)
    buy_cond = buy_cond.fillna(False).astype(bool)
    sell_cond = sell_cond.fillna(False).astype(bool)
    df["score"] = pd.to_numeric(score, errors="coerce").replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)

    # === SIGNAL BLOCK BEGIN (DO NOT EDIT) ===
    df = apply_guardrails(df, buy_cond, sell_cond, STRATEGY_META["sort_spec"])
    # === SIGNAL BLOCK END ===

    return df

Strategy = create_strategy_class(
    trade_function=trade_function,
    strategy_meta=STRATEGY_META,
    build_panel_features=build_panel_features,
    build_panel_signals=build_panel_signals,
    build_time_ok=build_time_ok,
    build_board_time_ok=build_board_time_ok,
)
