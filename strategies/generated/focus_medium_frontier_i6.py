from __future__ import annotations

from strategies.factory import create_strategy_class

import os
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
    _should_apply_timing_in_trade_func,
    align_timing_signal,
    apply_timing_filter,
    get_all_board_codes,
    get_board_members,
    read_board_index_cached,
    read_index_cached,
)
from strategies.templates.guardrails import apply_guardrails


def _int_env(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None:
        return default
    text = str(raw).strip()
    if not text:
        return default
    return int(text)


def _str_env(name: str, default: str) -> str:
    raw = os.environ.get(name)
    if raw is None:
        return default
    text = str(raw).strip()
    return text or default


def _float_env(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None:
        return default
    text = str(raw).strip()
    if not text:
        return default
    return float(text)


def _bool_env(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    text = str(raw).strip().lower()
    if text in {"1", "true", "yes", "y", "on"}:
        return True
    if text in {"0", "false", "no", "n", "off"}:
        return False
    return default


VARIANT = _str_env("FOCUS_VARIANT", "frontier").strip().lower()


STRATEGY_META = {
    "sort_spec": ["-score"],
    "use_index_timing": _bool_env("FOCUS_USE_INDEX_TIMING", True),
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "portfolio_num_j": _int_env("FOCUS_PORTFOLIO_J", 1),
    "portfolio_num_i": _int_env("FOCUS_PORTFOLIO_I", 6),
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
        )

    index_df = read_index_cached(
        "399006.SZ",
        pd.DataFrame(),
        start_date=start_date,
        end_date=end_date,
        columns=["trade_date", "close", "volume", "amount", "high", "low", "open"],
    )
    if index_df is None or index_df.empty:
        raise ValueError(f"index data empty for timing filter: stock_code={stock_code}")

    index_df = index_df.copy()
    index_df["trade_date"] = pd.to_datetime(index_df["trade_date"], errors="raise").dt.normalize()
    index_df = index_df.sort_values("trade_date", kind="mergesort")
    index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
    index_df["ret10"] = index_df["close"].pct_change(10)
    index_df["ret20"] = index_df["close"].pct_change(20)
    if VARIANT == "reversal_t1":
        idx_signal = (
            (index_df["ret10"] > _float_env("REV_RET10_MIN", -0.05))
            & (index_df["ret20"] > _float_env("REV_RET20_MIN", -0.08))
        )
    else:
        idx_signal = (
            (index_df["ret10"] > _float_env("FRONTIER_RET10_MIN", -0.0800))
            & (index_df["ret20"] > _float_env("FRONTIER_RET20_MIN", -0.1200))
        )
    index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
    return index_df


def build_board_time_ok(board_code: str) -> pd.DataFrame:
    from config import get_config
    from data import compute_trade_date_offset

    board_code = str(board_code or "").strip()
    if not board_code:
        raise ValueError("board_code 不能为空")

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
        )

    idx_df = read_board_index_cached(
        board_code,
        pd.DataFrame(),
        start_date=start_date,
        end_date=end_date,
        columns=["trade_date", "close", "volume", "open", "high", "low"],
    )
    if idx_df is None or idx_df.empty:
        raise ValueError(f"板块指数数据为空: {board_code}")

    idx_df = idx_df.copy()
    idx_df["trade_date"] = pd.to_datetime(idx_df["trade_date"], errors="raise").dt.normalize()
    idx_df = idx_df.sort_values("trade_date", kind="mergesort")
    idx_df["close"] = pd.to_numeric(idx_df["close"], errors="raise")
    idx_df["ma5"] = idx_df["close"].rolling(5, min_periods=5).mean()
    idx_df["ma60"] = idx_df["close"].rolling(60, min_periods=60).mean()
    idx_df["board_time_ok"] = (idx_df["ma5"] > idx_df["ma60"]).fillna(False).astype(bool)
    idx_df["time_ok"] = idx_df["board_time_ok"]
    return idx_df[["trade_date", "time_ok", "board_time_ok"]]


@lru_cache(maxsize=16)
def _board_timing_builder(board_code: str):
    def _fn(_ignored_stock_code: str) -> pd.DataFrame:
        return build_board_time_ok(board_code)

    _fn._timing_cache_by_stock = False  # type: ignore[attr-defined]
    return _fn


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df = normalize_columns(df)
    df = parse_trade_date(df)
    df = df.sort_values(by="trade_date", kind="mergesort").reset_index(drop=True)

    validate_no_duplicate_dates(df)
    validate_required_columns(df)

    df["ma_fast"] = df["close"].rolling(20, min_periods=20).mean()
    df["ma_mid"] = df["close"].rolling(60, min_periods=60).mean()
    df["ma_slow"] = df["close"].rolling(120, min_periods=120).mean()
    df["ret_1"] = df["close"].pct_change(1)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_20"] = df["close"].pct_change(20)
    df["ret_60"] = df["close"].pct_change(60)
    df["vol_20"] = df["ret_1"].rolling(20, min_periods=20).std()
    df["vol_ma_30"] = df["volume"].rolling(30, min_periods=30).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma_30"]).replace([np.inf, -np.inf], np.nan)
    df["ma_fast_slope"] = df["ma_fast"] - df["ma_fast"].shift(3)
    df["range_pct"] = (df["high"] - df["low"]) / df["close"]
    df["dev_20"] = df["close"] / df["ma_fast"] - 1.0

    candle_range = (df["high"] - df["low"]).replace(0, np.nan)
    body = (df["close"] - df["open"]).abs()
    lower_shadow = (df[["open", "close"]].min(axis=1) - df["low"]).clip(lower=0)
    upper_shadow = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0)
    df["body_pct"] = body / candle_range
    df["lower_shadow_pct"] = lower_shadow / candle_range
    df["upper_shadow_pct"] = upper_shadow / candle_range
    df["close_pos"] = (df["close"] - df["low"]) / candle_range

    delta = df["close"].diff()
    gain = delta.clip(lower=0).rolling(6, min_periods=6).mean()
    loss = (-delta.clip(upper=0)).rolling(6, min_periods=6).mean()
    rs = gain / loss
    df["rsi_6"] = 100 - (100 / (1 + rs))

    if VARIANT == "highwin_pullback":
        trend_strength = (df["ma_fast"] / df["ma_mid"] - 1.0).clip(lower=-0.1, upper=0.3)
        mom_60 = df["ret_60"].clip(lower=-0.4, upper=1.2)
        pullback = (-df["dev_20"]).clip(lower=0.0, upper=0.12)
        vol_penalty = df["vol_20"].clip(lower=0.0, upper=0.12)
        raw_score = 1.2 * mom_60 + 0.8 * trend_strength + 0.8 * pullback - 0.6 * vol_penalty
    elif VARIANT == "reversal_t1":
        range_score = df["range_pct"].clip(lower=0.0, upper=0.25)
        vol_score = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=4.0)
        body_score = df["body_pct"].clip(lower=0.0, upper=1.0)
        close_score = df["close_pos"].clip(lower=0.0, upper=1.0)
        shadow_penalty = df["lower_shadow_pct"].clip(lower=0.0, upper=1.0)
        upper_penalty = df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
        trend_score = (df["ma_fast"] / df["ma_mid"] - 1.0).clip(lower=-0.1, upper=0.3)
        raw_score = (
            1.4 * range_score
            + 0.8 * vol_score
            + 0.4 * body_score
            + 0.3 * close_score
            + 0.2 * trend_score
            - 0.9 * shadow_penalty
            - 0.4 * upper_penalty
        )
    else:
        drop_score = (-df["ret_1"]).clip(lower=0.0, upper=0.08)
        vol_score = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=4.0)
        trend_score = (df["ma_fast"] / df["ma_mid"] - 1.0).clip(lower=-0.08, upper=0.25)
        body_score = df["body_pct"].clip(lower=0.0, upper=1.0)
        close_score = df["close_pos"].clip(lower=0.0, upper=1.0)
        upper_penalty = df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
        raw_score = (
            0.7 * drop_score
            + 0.6 * vol_score
            + 0.8 * trend_score
            + 0.5 * body_score
            + 1.0 * close_score
            - 0.8 * upper_penalty
        )
    df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)

    use_index_timing = bool(STRATEGY_META.get("use_index_timing", False))
    use_board_timing = bool(STRATEGY_META.get("use_board_timing", False))
    require_board_member = bool(STRATEGY_META.get("require_board_member", False))
    apply_now = _should_apply_timing_in_trade_func()

    raw_board = STRATEGY_META.get("board_index_codes", STRATEGY_META.get("board_index_code", ""))
    if isinstance(raw_board, str):
        board_codes = [s.strip() for s in raw_board.split(",") if s.strip()]
    elif isinstance(raw_board, (list, tuple)):
        board_codes = [str(s).strip() for s in raw_board if str(s).strip()]
    else:
        board_codes = []
    board_codes = list(dict.fromkeys(board_codes))

    if not board_codes and (use_board_timing or require_board_member):
        board_codes = list(get_all_board_codes())
    if "require_board_member" not in STRATEGY_META:
        require_board_member = bool(board_codes)

    timing_ok = apply_timing_filter(
        df,
        build_time_ok=build_time_ok,
        use_index_timing=use_index_timing,
        apply_filter=apply_now,
    )

    if apply_now and board_codes:
        board_member_ok = pd.Series(False, index=df.index)
        board_time_ok = pd.Series(False, index=df.index)
        for code in board_codes:
            try:
                members = get_board_members(code)
            except Exception as exc:
                raise RuntimeError(f"读取板块成分失败: {code}: {exc}") from exc

            if require_board_member:
                member_mask = df["stock_code"].astype(str).str.upper().isin(members)
            else:
                member_mask = pd.Series(True, index=df.index)

            if use_board_timing:
                board_df = build_board_time_ok(code)
                idx_series = pd.Series(
                    board_df["board_time_ok"].astype(bool).to_numpy(),
                    index=board_df["trade_date"],
                )
                time_mask = align_timing_signal(idx_series, df)
            else:
                time_mask = pd.Series(True, index=df.index)

            board_member_ok |= member_mask
            board_time_ok |= time_mask

        df["board_member_ok"] = board_member_ok
        df["board_time_ok"] = board_time_ok

    if VARIANT == "highwin_pullback":
        trend_ok = (
            (df["ma_fast"] > df["ma_mid"])
            & (df["ma_mid"] > df["ma_slow"])
            & (df["ret_60"] > 0.12)
        )
        pullback_ok = (df["dev_20"] <= -0.03) & (df["dev_20"] >= -0.08)
        rebound_ok = df["ret_1"] >= 0.01
        liquidity_ok = df["vol_ratio"] >= 0.9
        buy_cond = trend_ok & pullback_ok & rebound_ok & liquidity_ok

        time_exit = buy_cond.shift(10)
        take_profit = (df["dev_20"] >= 0.06) | (df["ret_5"] >= 0.08)
        stop_loss = (df["dev_20"] <= -0.10) | (df["ret_1"] <= -0.08)
    elif VARIANT == "reversal_t1":
        trend_ok = (
            (df["ma_fast"] > df["ma_mid"])
            & (df["ma_mid"] > df["ma_slow"])
            & (df["ret_60"] > 0.04)
        )
        drop_ok = (df["ret_1"] <= -0.03) & (df["ret_1"] >= -0.045)
        range_ok = df["range_pct"] >= 0.07
        shape_ok = (
            (df["body_pct"] >= 0.32)
            & (df["lower_shadow_pct"] <= 0.16)
            & (df["upper_shadow_pct"] <= 0.24)
        )
        buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.8)

        time_exit = buy_cond.shift(4)
        take_profit = (df["ret_1"] >= 0.012) | (df["ret_3"] >= 0.025)
        stop_loss = (
            (df["ret_1"] <= -0.04)
            | (df["ret_3"] <= -0.05)
            | (df["close"] < df["ma_fast"])
        )
    else:
        frontier_trend_min = _float_env("FRONTIER_RET60_MIN", 0.0500)
        frontier_drop_low = _float_env("FRONTIER_DROP_LOW", -0.0460)
        frontier_drop_high = _float_env("FRONTIER_DROP_HIGH", -0.0280)
        frontier_range_min = _float_env("FRONTIER_RANGE_MIN", 0.06)
        frontier_body_min = _float_env("FRONTIER_BODY_MIN", 0.2850)
        frontier_lower_shadow_max = _float_env("FRONTIER_LOWER_SHADOW_MAX", 0.20)
        frontier_upper_shadow_max = _float_env("FRONTIER_UPPER_SHADOW_MAX", 0.2600)
        frontier_close_pos_min = _float_env("FRONTIER_CLOSE_POS_MIN", 0.0200)
        frontier_vol_min = _float_env("FRONTIER_VOL_MIN", 1.6250)
        frontier_hold_days = _int_env("FRONTIER_HOLD_DAYS", 4)
        frontier_tp1 = _float_env("FRONTIER_TP1", 0.0120)
        frontier_tp3 = _float_env("FRONTIER_TP3", 0.0260)
        frontier_sl1 = _float_env("FRONTIER_SL1", -0.0430)
        frontier_sl3 = _float_env("FRONTIER_SL3", -0.0520)
        trend_ok = (
            (df["ma_fast"] > df["ma_mid"])
            & (df["ma_mid"] > df["ma_slow"])
            & (df["ret_60"] > frontier_trend_min)
        )
        drop_ok = (df["ret_1"] <= frontier_drop_high) & (df["ret_1"] >= frontier_drop_low)
        range_ok = df["range_pct"] >= frontier_range_min
        shape_ok = (
            (df["body_pct"] >= frontier_body_min)
            & (df["lower_shadow_pct"] <= frontier_lower_shadow_max)
            & (df["upper_shadow_pct"] <= frontier_upper_shadow_max)
            & (df["close_pos"] >= frontier_close_pos_min)
        )
        buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= frontier_vol_min)

        time_exit = buy_cond.shift(frontier_hold_days)
        take_profit = (df["ret_1"] >= frontier_tp1) | (df["ret_3"] >= frontier_tp3)
        stop_loss = (
            (df["ret_1"] <= frontier_sl1)
            | (df["ret_3"] <= frontier_sl3)
            | (df["close"] < df["ma_fast"])
        )
    sell_cond = time_exit | take_profit | stop_loss

    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)

    _ = timing_ok
    df = apply_guardrails(df, buy_cond, sell_cond, STRATEGY_META["sort_spec"])
    return df

Strategy = create_strategy_class(
    trade_function=trade_function,
    strategy_meta=STRATEGY_META,
    build_time_ok=build_time_ok,
    build_board_time_ok=build_board_time_ok,
)
