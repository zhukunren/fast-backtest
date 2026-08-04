from __future__ import annotations

from strategies.api import resolve_backtest_window
from data.timing_readers import (
    read_board_index_for_timing,
    read_index_for_timing,
)

from functools import lru_cache

import numpy as np
import pandas as pd

from core.dataframe_utils import (
    normalize_columns,
    parse_trade_date,
    validate_no_duplicate_dates,
    validate_required_columns,
)
from core.market_timing import (
    apply_timing_filter,
)
from strategies.api import create_strategy_class
from strategies.api import apply_guardrails
from strategies.api import PANEL_SORTED_ATTR


STRATEGY_META = {
    "sort_spec": ["-score"],
    "price_columns": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "use_index_timing": True,
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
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
    """Index timing for accelerated chase entries."""
    cfg, start_date, end_date = resolve_backtest_window(stock_code)

    index_df = read_index_for_timing(
        "399006.SZ",
        pd.DataFrame(),
        start_date=start_date,
        end_date=end_date,
        columns=["trade_date", "close", "volume", "high", "low", "open"],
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
    idx_signal = (index_df["ret10"] > -0.08) & (index_df["ret20"] > -0.12)
    index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
    return index_df


def build_board_time_ok(board_code: str) -> pd.DataFrame:
    """Optional board timing contract. Disabled by STRATEGY_META."""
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
    idx_df["board_time_ok"] = idx_df["board_time_ok"].fillna(False).astype(bool)
    idx_df["time_ok"] = idx_df["board_time_ok"]
    return idx_df[["trade_date", "time_ok", "board_time_ok"]]


@lru_cache(maxsize=16)
def _board_timing_builder(board_code: str):
    def _fn(_ignored_stock_code: str) -> pd.DataFrame:
        return build_board_time_ok(board_code)

    _fn._timing_cache_by_stock = False  # type: ignore[attr-defined]
    return _fn


_PANEL_ROW_ORDER = "__panel_row_order__"
_PANEL_FEATURE_COLUMNS = (
    "ret_1",
    "ret_3",
    "ret_5",
    "ret_20",
    "ret_60",
    "prev_ret_1",
    "ma5",
    "ma10",
    "ma_fast",
    "ma_mid",
    "ma_slow",
    "ma20",
    "ma60",
    "high_20_prior",
    "vol_ma_20",
    "vol_ma_30",
    "vol_ratio20",
    "vol_ratio",
    "range_pct",
    "close_pos",
    "body_pct",
    "body_pct_abs",
    "lower_shadow_pct",
    "upper_shadow_pct",
)


def _prepare_panel_frame(panel: pd.DataFrame) -> tuple[pd.DataFrame, bool]:
    source_marked_sorted = panel.attrs.get(PANEL_SORTED_ATTR) is True
    out = normalize_columns(panel.copy())
    out = parse_trade_date(out)
    validate_required_columns(out)
    if _PANEL_ROW_ORDER in out.columns:
        raise ValueError(f"panel column is reserved: {_PANEL_ROW_ORDER}")
    duplicate_mask = out.duplicated(["stock_code", "trade_date"], keep=False)
    if bool(duplicate_mask.any()):
        sample = (
            out.loc[duplicate_mask, ["stock_code", "trade_date"]]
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


def _restore_panel_order(out: pd.DataFrame, *, source_marked_sorted: bool) -> pd.DataFrame:
    out = (
        out.sort_values(_PANEL_ROW_ORDER, kind="mergesort")
        .drop(columns=[_PANEL_ROW_ORDER])
        .reset_index(drop=True)
    )
    if source_marked_sorted:
        out.attrs[PANEL_SORTED_ATTR] = True
    else:
        out.attrs.pop(PANEL_SORTED_ATTR, None)
    return out


def _group_rolling_mean(grouped, column: str, window: int) -> pd.Series:
    return (
        grouped[column]
        .rolling(window, min_periods=window)
        .mean()
        .reset_index(level=0, drop=True)
    )


def _group_shifted_rolling_max(
    out: pd.DataFrame,
    grouped,
    column: str,
    window: int,
) -> pd.Series:
    shifted = grouped[column].shift(1)
    return (
        shifted.groupby(out["stock_code"], sort=False)
        .rolling(window, min_periods=window)
        .max()
        .reset_index(level=0, drop=True)
    )


def build_panel_features(panel: pd.DataFrame) -> pd.DataFrame:
    out, source_marked_sorted = _prepare_panel_frame(panel)
    grouped = out.groupby("stock_code", sort=False)
    close = out["close"]
    for window in (1, 3, 5, 20, 60):
        out[f"ret_{window}"] = close / grouped["close"].shift(window) - 1.0
    out["prev_ret_1"] = out["ret_1"].groupby(out["stock_code"], sort=False).shift(1)

    out["ma5"] = _group_rolling_mean(grouped, "close", 5)
    out["ma10"] = _group_rolling_mean(grouped, "close", 10)
    out["ma_fast"] = _group_rolling_mean(grouped, "close", 20)
    out["ma_mid"] = _group_rolling_mean(grouped, "close", 60)
    out["ma_slow"] = _group_rolling_mean(grouped, "close", 120)
    out["ma20"] = out["ma_fast"]
    out["ma60"] = out["ma_mid"]

    out["high_20_prior"] = _group_shifted_rolling_max(out, grouped, "high", 20)
    out["vol_ma_20"] = _group_rolling_mean(grouped, "volume", 20)
    out["vol_ma_30"] = _group_rolling_mean(grouped, "volume", 30)
    out["vol_ratio20"] = (out["volume"] / out["vol_ma_20"]).replace(
        [np.inf, -np.inf], np.nan
    )
    out["vol_ratio"] = (out["volume"] / out["vol_ma_30"]).replace(
        [np.inf, -np.inf], np.nan
    )
    out["range_pct"] = (out["high"] - out["low"]) / out["close"]

    candle_range = (out["high"] - out["low"]).replace(0, np.nan)
    out["close_pos"] = ((out["close"] - out["low"]) / candle_range).replace(
        [np.inf, -np.inf], np.nan
    )
    out["body_pct"] = ((out["close"] - out["open"]) / candle_range).replace(
        [np.inf, -np.inf], np.nan
    )
    body_abs = (out["close"] - out["open"]).abs()
    out["body_pct_abs"] = (body_abs / candle_range).replace([np.inf, -np.inf], np.nan)
    lower_shadow = (out[["open", "close"]].min(axis=1) - out["low"]).clip(lower=0)
    upper_shadow = (out["high"] - out[["open", "close"]].max(axis=1)).clip(lower=0)
    out["lower_shadow_pct"] = (lower_shadow / candle_range).replace(
        [np.inf, -np.inf], np.nan
    )
    out["upper_shadow_pct"] = (upper_shadow / candle_range).replace(
        [np.inf, -np.inf], np.nan
    )
    return _restore_panel_order(out, source_marked_sorted=source_marked_sorted)


def build_panel_signals(panel: pd.DataFrame) -> pd.DataFrame:
    if not all(column in panel.columns for column in _PANEL_FEATURE_COLUMNS):
        panel = build_panel_features(panel)
    out, source_marked_sorted = _prepare_panel_frame(panel)
    codes = out["stock_code"]

    drop_score = (-out["ret_1"]).clip(lower=0.0, upper=0.08)
    vol_score = (out["vol_ratio"] - 1.0).clip(lower=-0.5, upper=4.0)
    trend_score = (out["ma_fast"] / out["ma_mid"] - 1.0).clip(lower=-0.08, upper=0.25)
    pull_score = (
        0.7 * drop_score
        + 0.6 * vol_score
        + 0.8 * trend_score
        + 0.5 * out["body_pct_abs"].clip(lower=0.0, upper=1.0)
        + 1.0 * out["close_pos"].clip(lower=0.0, upper=1.0)
        - 0.8 * out["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
    )
    chase_score = (
        2.0 * out["ret_3"].clip(lower=-0.5, upper=1.0)
        + 1.6 * out["ret_5"].clip(lower=-0.5, upper=1.2)
        + 0.8 * out["ret_20"].clip(lower=-0.8, upper=2.0)
        + 0.25 * out["vol_ratio20"].clip(lower=0.0, upper=5.0)
        + 0.9 * out["close_pos"].clip(lower=0.0, upper=1.0)
        - 0.5 * out["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
    )

    pull_trend = (
        (out["ma_fast"] > out["ma_mid"])
        & (out["ma_mid"] > out["ma_slow"])
        & (out["ret_60"] > 0.05)
    )
    pull_drop = (out["ret_1"] <= -0.028) & (out["ret_1"] >= -0.046)
    pull_shape = (
        (out["range_pct"] >= 0.06)
        & (out["body_pct_abs"] >= 0.285)
        & (out["lower_shadow_pct"] <= 0.20)
        & (out["upper_shadow_pct"] <= 0.26)
        & (out["close_pos"] >= 0.02)
    )
    pull_buy = pull_trend & pull_drop & pull_shape & (out["vol_ratio"] >= 1.625)

    is_2026 = out["trade_date"] >= pd.Timestamp("2026-01-01")
    chase_breakout = out["close"] > out["high_20_prior"]
    chase_trend = (out["close"] > out["ma20"]) & (out["ma5"] > out["ma10"])
    chase_accel = (
        (out["ret_1"] >= 0.09)
        & (out["ret_1"] <= 0.19)
        & (out["ret_3"] >= 0.16)
        & (out["ret_5"] >= 0.22)
        & (out["prev_ret_1"] >= 0.035)
    )
    chase_candle = (
        (out["close_pos"] >= 0.72)
        & (out["body_pct"] >= 0.35)
        & (out["upper_shadow_pct"] <= 0.22)
    )
    chase_raw = (
        is_2026
        & chase_breakout
        & chase_trend
        & chase_accel
        & chase_candle
        & (out["vol_ratio20"] >= 1.2)
    )
    chase_recent = chase_raw.groupby(codes, sort=False).shift(1)
    chase_recent = (
        chase_recent.groupby(codes, sort=False)
        .rolling(5, min_periods=1)
        .sum()
        .reset_index(level=0, drop=True)
    )
    chase_buy = chase_raw & (chase_recent.fillna(0) <= 0)

    out["score"] = np.where(chase_buy, 4.0 + chase_score, pull_score)
    out["score"] = (
        pd.to_numeric(out["score"], errors="coerce")
        .replace([np.inf, -np.inf], np.nan)
        .fillna(-1e9)
        .astype(float)
    )
    buy_cond = (pull_buy | chase_buy).fillna(False)
    pull_exit = pull_buy.groupby(codes, sort=False).shift(5)
    chase_exit = chase_buy.groupby(codes, sort=False).shift(5)
    take_profit = out["ret_3"] >= 0.04
    stop_loss = (
        (out["ret_1"] <= -0.043)
        | (out["ret_3"] <= -0.052)
        | (out["close"] < out["ma_fast"])
    )
    sell_cond = (pull_exit | chase_exit | take_profit | stop_loss).fillna(False)
    out = apply_guardrails(out, buy_cond, sell_cond, STRATEGY_META["sort_spec"])
    return _restore_panel_order(out, source_marked_sorted=source_marked_sorted)


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    """
    Template-compatible chase strategy.

    Combines a high-win strong-trend pullback entry with a 2026 breakout chase
    overlay. Only current and historical bars are used.
    """
    df = df.copy()
    df = normalize_columns(df)
    df = parse_trade_date(df)
    df = df.sort_values(by="trade_date", kind="mergesort").reset_index(drop=True)

    validate_no_duplicate_dates(df)
    validate_required_columns(df)

    # Shared indicators.
    df["ret_1"] = df["close"].pct_change(1)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_20"] = df["close"].pct_change(20)
    df["ret_60"] = df["close"].pct_change(60)
    df["prev_ret_1"] = df["ret_1"].shift(1)

    df["ma5"] = df["close"].rolling(5, min_periods=5).mean()
    df["ma10"] = df["close"].rolling(10, min_periods=10).mean()
    df["ma_fast"] = df["close"].rolling(20, min_periods=20).mean()
    df["ma_mid"] = df["close"].rolling(60, min_periods=60).mean()
    df["ma_slow"] = df["close"].rolling(120, min_periods=120).mean()
    df["ma20"] = df["ma_fast"]
    df["ma60"] = df["ma_mid"]

    df["high_20_prior"] = df["high"].shift(1).rolling(20, min_periods=20).max()
    df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ma_30"] = df["volume"].rolling(30, min_periods=30).mean()
    df["vol_ratio20"] = (df["volume"] / df["vol_ma_20"]).replace([np.inf, -np.inf], np.nan)
    df["vol_ratio"] = (df["volume"] / df["vol_ma_30"]).replace([np.inf, -np.inf], np.nan)
    df["range_pct"] = (df["high"] - df["low"]) / df["close"]

    candle_range = (df["high"] - df["low"]).replace(0, np.nan)
    df["close_pos"] = ((df["close"] - df["low"]) / candle_range).replace([np.inf, -np.inf], np.nan)
    df["body_pct"] = ((df["close"] - df["open"]) / candle_range).replace([np.inf, -np.inf], np.nan)
    body_abs = (df["close"] - df["open"]).abs()
    df["body_pct_abs"] = (body_abs / candle_range).replace([np.inf, -np.inf], np.nan)
    lower_shadow = (df[["open", "close"]].min(axis=1) - df["low"]).clip(lower=0)
    upper_shadow = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0)
    df["lower_shadow_pct"] = (lower_shadow / candle_range).replace([np.inf, -np.inf], np.nan)
    df["upper_shadow_pct"] = (upper_shadow / candle_range).replace([np.inf, -np.inf], np.nan)

    # Pullback and breakout scores share the required TopN field.
    drop_score = (-df["ret_1"]).clip(lower=0.0, upper=0.08)
    vol_score = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=4.0)
    trend_score = (df["ma_fast"] / df["ma_mid"] - 1.0).clip(lower=-0.08, upper=0.25)
    pull_score = (
        0.7 * drop_score
        + 0.6 * vol_score
        + 0.8 * trend_score
        + 0.5 * df["body_pct_abs"].clip(lower=0.0, upper=1.0)
        + 1.0 * df["close_pos"].clip(lower=0.0, upper=1.0)
        - 0.8 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
    )
    chase_score = (
        2.0 * df["ret_3"].clip(lower=-0.5, upper=1.0)
        + 1.6 * df["ret_5"].clip(lower=-0.5, upper=1.2)
        + 0.8 * df["ret_20"].clip(lower=-0.8, upper=2.0)
        + 0.25 * df["vol_ratio20"].clip(lower=0.0, upper=5.0)
        + 0.9 * df["close_pos"].clip(lower=0.0, upper=1.0)
        - 0.5 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
    )

    # Timing is applied in the common timing stage unless explicitly configured
    # to run inside trade_function.
    apply_timing_filter(
        df,
        build_time_ok=build_time_ok,
        use_index_timing=bool(STRATEGY_META.get("use_index_timing", False)),
        apply_filter=False,
    )

    pull_trend = (
        (df["ma_fast"] > df["ma_mid"])
        & (df["ma_mid"] > df["ma_slow"])
        & (df["ret_60"] > 0.05)
    )
    pull_drop = (df["ret_1"] <= -0.028) & (df["ret_1"] >= -0.046)
    pull_shape = (
        (df["range_pct"] >= 0.06)
        & (df["body_pct_abs"] >= 0.285)
        & (df["lower_shadow_pct"] <= 0.20)
        & (df["upper_shadow_pct"] <= 0.26)
        & (df["close_pos"] >= 0.02)
    )
    pull_buy = pull_trend & pull_drop & pull_shape & (df["vol_ratio"] >= 1.625)

    is_2026 = df["trade_date"] >= pd.Timestamp("2026-01-01")
    chase_breakout = df["close"] > df["high_20_prior"]
    chase_trend = (df["close"] > df["ma20"]) & (df["ma5"] > df["ma10"])
    chase_accel = (
        (df["ret_1"] >= 0.09)
        & (df["ret_1"] <= 0.19)
        & (df["ret_3"] >= 0.16)
        & (df["ret_5"] >= 0.22)
        & (df["prev_ret_1"] >= 0.035)
    )
    chase_candle = (
        (df["close_pos"] >= 0.72)
        & (df["body_pct"] >= 0.35)
        & (df["upper_shadow_pct"] <= 0.22)
    )
    chase_raw = (
        is_2026
        & chase_breakout
        & chase_trend
        & chase_accel
        & chase_candle
        & (df["vol_ratio20"] >= 1.2)
    )
    chase_recent = chase_raw.shift(1).rolling(5, min_periods=1).sum()
    chase_buy = chase_raw & (chase_recent.fillna(0) <= 0)

    df["score"] = np.where(chase_buy, 4.0 + chase_score, pull_score)
    df["score"] = pd.to_numeric(df["score"], errors="coerce")
    df["score"] = df["score"].replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)

    buy_cond = pull_buy | chase_buy
    pull_exit = pull_buy.shift(5)
    chase_exit = chase_buy.shift(5)
    take_profit = df["ret_3"] >= 0.04
    stop_loss = (df["ret_1"] <= -0.043) | (df["ret_3"] <= -0.052) | (df["close"] < df["ma_fast"])
    sell_cond = pull_exit | chase_exit | take_profit | stop_loss

    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)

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
