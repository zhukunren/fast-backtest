from __future__ import annotations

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
from strategies.factory import create_strategy_class
from strategies.templates.guardrails import apply_guardrails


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
    from config import get_config
    from data import compute_trade_date_offset

    cfg = get_config()
    start_date = str(cfg.backtest.start_time)
    end_date = str(cfg.backtest.end_time)
    offset_days = int(getattr(cfg.backtest, "offset_days", 0) or 0)
    if offset_days > 0:
        start_date, end_date = compute_trade_date_offset(
            start_date,
            end_date,
            offset_days,
            exchange=cfg.tushare.exchange,
            cal_start=cfg.tushare.trade_cal_start,
            cal_end=cfg.tushare.trade_cal_end,
            allow_clamp=True,
            stock_code=stock_code,
            cfg=cfg,
        )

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
    from config import get_config
    from data import compute_trade_date_offset

    board_code = str(board_code or "").strip()
    if not board_code:
        raise ValueError("board_code is required")

    cfg = get_config()
    start_date = str(cfg.backtest.start_time)
    end_date = str(cfg.backtest.end_time)
    offset_days = int(getattr(cfg.backtest, "offset_days", 0) or 0)
    if offset_days > 0:
        start_date, end_date = compute_trade_date_offset(
            start_date,
            end_date,
            offset_days,
            exchange=cfg.tushare.exchange,
            cal_start=cfg.tushare.trade_cal_start,
            cal_end=cfg.tushare.trade_cal_end,
            allow_clamp=True,
            stock_code=board_code,
            cfg=cfg,
        )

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
    build_time_ok=build_time_ok,
    build_board_time_ok=build_board_time_ok,
)
