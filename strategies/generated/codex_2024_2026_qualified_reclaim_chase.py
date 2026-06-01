from __future__ import annotations

from data.timing_readers import (
    read_board_index_for_timing,
    read_index_for_timing,
)

from functools import lru_cache
import os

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
    create_index_timing_cache,
)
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
from core.market_rules import infer_limit_percent_series, resolve_main_limit_percent
from strategies.factory import create_strategy_class
from strategies.templates.guardrails import apply_guardrails


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return float(default)
    try:
        return float(raw)
    except ValueError:
        return float(default)


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return int(default)
    try:
        return int(float(raw))
    except ValueError:
        return int(default)


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return bool(default)
    return raw.strip().lower() in {"1", "true", "yes", "y", "on"}


PARAMS = {
    "idx_ret10_floor": _env_float("CQRC_IDX_RET10_FLOOR", -0.08),
    "idx_ret20_floor": _env_float("CQRC_IDX_RET20_FLOOR", -0.12),
    "idx_ret20_hot": _env_float("CQRC_IDX_RET20_HOT", 0.06),
    "idx_hot_pullback_ret20": _env_float("CQRC_IDX_HOT_PULLBACK_RET20", 0.10),
    "idx_hot_pullback_ret5": _env_float("CQRC_IDX_HOT_PULLBACK_RET5", 0.0),
    "pull_ret1_min": _env_float("CQRC_PULL_RET1_MIN", -0.046),
    "pull_ret1_max": _env_float("CQRC_PULL_RET1_MAX", -0.028),
    "pull_vol_ratio_min": _env_float("CQRC_PULL_VOL_RATIO_MIN", 1.625),
    "allow_pull_2026": _env_bool("CQRC_ALLOW_PULL_2026", False),
    "chase_ret1_min": _env_float("CQRC_CHASE_RET1_MIN", 0.09),
    "chase_ret1_max": _env_float("CQRC_CHASE_RET1_MAX", 0.19),
    "chase_ret3_min": _env_float("CQRC_CHASE_RET3_MIN", 0.16),
    "chase_ret5_min": _env_float("CQRC_CHASE_RET5_MIN", 0.22),
    "chase_prev_ret1_min": _env_float("CQRC_CHASE_PREV_RET1_MIN", 0.035),
    "chase_close_pos_min": _env_float("CQRC_CHASE_CLOSE_POS_MIN", 0.80),
    "chase_body_min": _env_float("CQRC_CHASE_BODY_MIN", 0.35),
    "chase_upper_max": _env_float("CQRC_CHASE_UPPER_MAX", 0.22),
    "chase_lower_max": _env_float("CQRC_CHASE_LOWER_MAX", 0.24),
    "chase_ret5_max": _env_float("CQRC_CHASE_RET5_MAX", 0.70),
    "chase_vol20_min": _env_float("CQRC_CHASE_VOL20_MIN", 1.20),
    "chase_cooldown_days": _env_int("CQRC_CHASE_COOLDOWN_DAYS", 5),
    "chase_score_bonus": _env_float("CQRC_CHASE_SCORE_BONUS", 4.0),
    "chase_score_ret3_w": _env_float("CQRC_CHASE_SCORE_RET3_W", 2.0),
    "chase_score_ret5_w": _env_float("CQRC_CHASE_SCORE_RET5_W", 1.6),
    "chase_score_ret20_w": _env_float("CQRC_CHASE_SCORE_RET20_W", 0.8),
    "chase_score_vol20_w": _env_float("CQRC_CHASE_SCORE_VOL20_W", 0.0),
    "chase_score_close_pos_w": _env_float("CQRC_CHASE_SCORE_CLOSE_POS_W", 0.9),
    "chase_score_upper_w": _env_float("CQRC_CHASE_SCORE_UPPER_W", 0.5),
    "exit_hold_days": _env_int("CQRC_EXIT_HOLD_DAYS", 5),
    "exit_take_ret3": _env_float("CQRC_EXIT_TAKE_RET3", 0.04),
    "exit_stop_ret1": _env_float("CQRC_EXIT_STOP_RET1", -0.043),
    "exit_stop_ret3": _env_float("CQRC_EXIT_STOP_RET3", -0.052),
    "exit_ma_stop": _env_bool("CQRC_EXIT_MA_STOP", True),
    "portfolio_num_j": _env_int("CQRC_PORTFOLIO_NUM_J", 2),
    "portfolio_num_i": _env_int("CQRC_PORTFOLIO_NUM_I", 2),
}


STRATEGY_META = {
    "sort_spec": ["-score"],
    "price_columns": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "use_index_timing": True,
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "portfolio_num_j": max(2, PARAMS["portfolio_num_j"]),
    "portfolio_num_i": max(2, PARAMS["portfolio_num_i"]),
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
    """创业板宽松风险开关：仅屏蔽快速下跌段，避免过度压低强势追击窗口。"""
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
    index_df["ret5"] = index_df["close"].pct_change(5)
    index_df["ma20"] = index_df["close"].rolling(20, min_periods=20).mean()
    index_df["dev20"] = index_df["close"] / index_df["ma20"] - 1.0
    base_ok = (index_df["ret10"] > PARAMS["idx_ret10_floor"]) & (
        index_df["ret20"] > PARAMS["idx_ret20_floor"]
    )
    hot_pullback = (index_df["ret20"] >= PARAMS["idx_hot_pullback_ret20"]) & (
        index_df["ret5"] <= PARAMS["idx_hot_pullback_ret5"]
    )
    overheat_2026 = (index_df["trade_date"] >= pd.Timestamp("2026-01-01")) & (
        index_df["ret20"] >= PARAMS["idx_ret20_hot"]
    ) & (~hot_pullback)
    index_df["time_ok"] = (base_ok & (~overheat_2026)).fillna(False)
    return index_df


def build_board_time_ok(board_code: str) -> pd.DataFrame:
    """保留模板要求的板块择时接口；当前策略不启用板块择时。"""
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


FEATURE_COLUMNS = (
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


def _prepare_single_stock_frame(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df = normalize_columns(df)
    df = parse_trade_date(df)
    df = df.sort_values(by="trade_date", kind="mergesort").reset_index(drop=True)

    validate_no_duplicate_dates(df)
    validate_required_columns(df)
    return df


def _compute_single_stock_features(df: pd.DataFrame) -> pd.DataFrame:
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
    return df


def _ensure_single_stock_features(df: pd.DataFrame) -> pd.DataFrame:
    if all(col in df.columns for col in FEATURE_COLUMNS):
        return df
    return _compute_single_stock_features(df)


def build_panel_features(panel: pd.DataFrame) -> pd.DataFrame:
    panel = panel.copy()
    panel = normalize_columns(panel)
    panel = parse_trade_date(panel)
    panel = panel.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    validate_required_columns(panel)

    duplicate_mask = panel.duplicated(subset=["stock_code", "trade_date"], keep=False)
    if duplicate_mask.any():
        sample = panel.loc[duplicate_mask, ["trade_date", "stock_code"]].head(10).to_dict(orient="records")
        raise ValueError(f"panel has duplicate stock_code+trade_date rows: {sample}")

    grouped = panel.groupby("stock_code", sort=False)
    panel["ret_1"] = grouped["close"].pct_change(1)
    panel["ret_3"] = grouped["close"].pct_change(3)
    panel["ret_5"] = grouped["close"].pct_change(5)
    panel["ret_20"] = grouped["close"].pct_change(20)
    panel["ret_60"] = grouped["close"].pct_change(60)
    panel["prev_ret_1"] = grouped["ret_1"].shift(1)

    panel["ma5"] = grouped["close"].transform(lambda s: s.rolling(5, min_periods=5).mean())
    panel["ma10"] = grouped["close"].transform(lambda s: s.rolling(10, min_periods=10).mean())
    panel["ma_fast"] = grouped["close"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    panel["ma_mid"] = grouped["close"].transform(lambda s: s.rolling(60, min_periods=60).mean())
    panel["ma_slow"] = grouped["close"].transform(lambda s: s.rolling(120, min_periods=120).mean())
    panel["ma20"] = panel["ma_fast"]
    panel["ma60"] = panel["ma_mid"]

    panel["high_20_prior"] = grouped["high"].transform(lambda s: s.shift(1).rolling(20, min_periods=20).max())
    panel["vol_ma_20"] = grouped["volume"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    panel["vol_ma_30"] = grouped["volume"].transform(lambda s: s.rolling(30, min_periods=30).mean())
    panel["vol_ratio20"] = (panel["volume"] / panel["vol_ma_20"]).replace([np.inf, -np.inf], np.nan)
    panel["vol_ratio"] = (panel["volume"] / panel["vol_ma_30"]).replace([np.inf, -np.inf], np.nan)
    panel["range_pct"] = (panel["high"] - panel["low"]) / panel["close"]

    candle_range = (panel["high"] - panel["low"]).replace(0, np.nan)
    panel["close_pos"] = ((panel["close"] - panel["low"]) / candle_range).replace([np.inf, -np.inf], np.nan)
    panel["body_pct"] = ((panel["close"] - panel["open"]) / candle_range).replace([np.inf, -np.inf], np.nan)
    body_abs = (panel["close"] - panel["open"]).abs()
    panel["body_pct_abs"] = (body_abs / candle_range).replace([np.inf, -np.inf], np.nan)
    lower_shadow = (panel[["open", "close"]].min(axis=1) - panel["low"]).clip(lower=0)
    upper_shadow = (panel["high"] - panel[["open", "close"]].max(axis=1)).clip(lower=0)
    panel["lower_shadow_pct"] = (lower_shadow / candle_range).replace([np.inf, -np.inf], np.nan)
    panel["upper_shadow_pct"] = (upper_shadow / candle_range).replace([np.inf, -np.inf], np.nan)
    return panel


def _build_raw_signal_conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.Series]:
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
        PARAMS["chase_score_ret3_w"] * df["ret_3"].clip(lower=-0.5, upper=1.0)
        + PARAMS["chase_score_ret5_w"] * df["ret_5"].clip(lower=-0.5, upper=1.2)
        + PARAMS["chase_score_ret20_w"] * df["ret_20"].clip(lower=-0.8, upper=2.0)
        + PARAMS["chase_score_vol20_w"] * df["vol_ratio20"].clip(lower=0.0, upper=5.0)
        + PARAMS["chase_score_close_pos_w"] * df["close_pos"].clip(lower=0.0, upper=1.0)
        - PARAMS["chase_score_upper_w"] * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
    )

    pull_trend = (
        (df["ma_fast"] > df["ma_mid"])
        & (df["ma_mid"] > df["ma_slow"])
        & (df["ret_60"] > 0.05)
    )
    pull_drop = (df["ret_1"] <= PARAMS["pull_ret1_max"]) & (df["ret_1"] >= PARAMS["pull_ret1_min"])
    pull_shape = (
        (df["range_pct"] >= 0.06)
        & (df["body_pct_abs"] >= 0.285)
        & (df["lower_shadow_pct"] <= 0.20)
        & (df["upper_shadow_pct"] <= 0.26)
        & (df["close_pos"] >= 0.02)
    )
    is_pull_disabled_window = df["trade_date"] >= pd.Timestamp("2026-01-01")
    is_chase_window = df["trade_date"] >= pd.Timestamp("2024-01-01")
    pull_buy = pull_trend & pull_drop & pull_shape & (df["vol_ratio"] >= PARAMS["pull_vol_ratio_min"])
    if not PARAMS["allow_pull_2026"]:
        pull_buy = pull_buy & (~is_pull_disabled_window)
    chase_breakout = df["close"] > df["high_20_prior"]
    chase_trend = (df["close"] > df["ma20"]) & (df["ma5"] > df["ma10"])
    chase_accel = (
        (df["ret_1"] >= PARAMS["chase_ret1_min"])
        & (df["ret_1"] <= PARAMS["chase_ret1_max"])
        & (df["ret_3"] >= PARAMS["chase_ret3_min"])
        & (df["ret_5"] >= PARAMS["chase_ret5_min"])
        & (df["prev_ret_1"] >= PARAMS["chase_prev_ret1_min"])
    )
    chase_candle = (
        (df["close_pos"] >= PARAMS["chase_close_pos_min"])
        & (df["body_pct"] >= PARAMS["chase_body_min"])
        & (df["upper_shadow_pct"] <= PARAMS["chase_upper_max"])
        & (df["lower_shadow_pct"] <= PARAMS["chase_lower_max"])
        & (df["ret_5"] <= PARAMS["chase_ret5_max"])
    )
    chase_raw = (
        is_chase_window
        & chase_breakout
        & chase_trend
        & chase_accel
        & chase_candle
        & (df["vol_ratio20"] >= PARAMS["chase_vol20_min"])
    )
    chase_recent = chase_raw.shift(1).rolling(PARAMS["chase_cooldown_days"], min_periods=1).sum()
    chase_buy = chase_raw & (chase_recent.fillna(0) <= 0)

    score = np.where(chase_buy, PARAMS["chase_score_bonus"] + chase_score, pull_score)
    score = pd.Series(score, index=df.index)
    buy_cond = (pull_buy | chase_buy).fillna(False)
    pull_exit = pull_buy.shift(PARAMS["exit_hold_days"])
    chase_exit = chase_buy.shift(PARAMS["exit_hold_days"])
    take_profit = df["ret_3"] >= PARAMS["exit_take_ret3"]
    stop_loss = (df["ret_1"] <= PARAMS["exit_stop_ret1"]) | (df["ret_3"] <= PARAMS["exit_stop_ret3"])
    if PARAMS["exit_ma_stop"]:
        stop_loss = stop_loss | (df["close"] < df["ma_fast"])
    sell_cond = (pull_exit | chase_exit | take_profit | stop_loss).fillna(False)
    return buy_cond, sell_cond, score


def build_panel_signals(panel: pd.DataFrame) -> pd.DataFrame:
    from config import get_config

    cfg = get_config()
    if not all(col in panel.columns for col in FEATURE_COLUMNS):
        panel = build_panel_features(panel)
    out = panel.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True).copy()
    buy_cond, sell_cond, score = _build_raw_signal_conditions(out)
    out["score"] = pd.to_numeric(score, errors="coerce").replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)

    buy_raw = pd.Series(buy_cond, index=out.index, copy=False).fillna(False).to_numpy(dtype=bool, copy=False)
    sell_raw = pd.Series(sell_cond, index=out.index, copy=False).fillna(False).to_numpy(dtype=bool, copy=False)
    next_open = out.groupby("stock_code", sort=False)["open"].shift(-1).to_numpy(dtype="float64", copy=False)
    close_arr = out["close"].to_numpy(dtype="float64", copy=True)
    close_arr[close_arr == 0.0] = np.nan
    next_open_chg_pct = (next_open / close_arr - 1.0) * 100.0
    name_series = out["stock_name"] if "stock_name" in out.columns else None
    limit_pct = infer_limit_percent_series(
        out["stock_code"].astype(str),
        base_main_pct=resolve_main_limit_percent(cfg=cfg),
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
    keep_cols = [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "score",
        RISK_COL_NEXT_UP_LIMIT_OK,
        SIGNAL_COL_BUY_RAW,
        SIGNAL_COL_SELL_RAW,
        SIGNAL_COL_BUY,
        SIGNAL_COL_SELL,
        SIGNAL_COL_DIRECTION,
    ]
    if "time_ok" in out.columns:
        keep_cols.append("time_ok")
    if "stock_name" in out.columns:
        keep_cols.append("stock_name")
    return out.loc[:, [col for col in keep_cols if col in out.columns]]


def build_v2_signals(panel: pd.DataFrame) -> pd.DataFrame:
    """
    V2 原生事件流入口：一次性处理全市场 panel，仅返回买入事件。

    V2 的退出、仓位与再平衡语义由独立 rule profile / portfolio policy
    负责；这里不复用 V1 的 per-symbol 状态机。
    """
    signals = build_panel_signals(panel)
    if signals.empty:
        return pd.DataFrame(columns=["trade_date", "stock_code", "side", "score"])

    event_mask = signals[SIGNAL_COL_BUY].fillna(False).astype(bool)
    if not event_mask.any():
        return pd.DataFrame(columns=["trade_date", "stock_code", "side", "score"])

    out = signals.loc[event_mask].copy()
    out[SIGNAL_COL_DIRECTION] = DIRECTION_BUY
    out["side"] = "long"
    keep_cols = [
        "trade_date",
        "stock_code",
        "side",
        "score",
        "open",
        "high",
        "low",
        "close",
        "volume",
        RISK_COL_NEXT_UP_LIMIT_OK,
        SIGNAL_COL_BUY_RAW,
        SIGNAL_COL_SELL_RAW,
        SIGNAL_COL_BUY,
        SIGNAL_COL_SELL,
        SIGNAL_COL_DIRECTION,
    ]
    if "time_ok" in out.columns:
        keep_cols.append("time_ok")
    if "stock_name" in out.columns:
        keep_cols.append("stock_name")
    return out.loc[:, [col for col in keep_cols if col in out.columns]]


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    """
    模板化 RAW 信号策略：趋势回撤修复为主体，2026 后叠加强势突破追击。

    所有 rolling/shift 均在按 trade_date 排序之后计算，不使用未来数据。
    """
    df = _prepare_single_stock_frame(df)
    df = _ensure_single_stock_features(df)

    apply_timing_filter(
        df,
        build_time_ok=build_time_ok,
        use_index_timing=bool(STRATEGY_META.get("use_index_timing", False)),
        apply_filter=False,
        timing_cache=create_index_timing_cache(),
        cache_key_scope=("trade_function", "trade_function", 0),
    )

    buy_cond, sell_cond, score = _build_raw_signal_conditions(df)
    df["score"] = score
    df["score"] = pd.to_numeric(df["score"], errors="coerce")
    df["score"] = df["score"].replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)

    # === SIGNAL BLOCK BEGIN (DO NOT EDIT) ===
    df = apply_guardrails(df, buy_cond, sell_cond, STRATEGY_META["sort_spec"])
    # === SIGNAL BLOCK END ===

    return df


Strategy = create_strategy_class(
    trade_function=trade_function,
    strategy_meta=STRATEGY_META,
    build_panel_features=build_panel_features,
    build_panel_signals=build_panel_signals,
    build_v2_signals=build_v2_signals,
    build_time_ok=build_time_ok,
    build_board_time_ok=build_board_time_ok,
)
