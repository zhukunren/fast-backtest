from __future__ import annotations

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
    align_timing_signal,
    get_board_members,
    get_all_board_codes,
    _should_apply_timing_in_trade_func,
    read_index_cached,
    read_board_index_cached,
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


STRATEGY_META = {
    "sort_spec": ["-score"],
    "use_index_timing": _bool_env("VCR_USE_INDEX_TIMING", True),
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "portfolio_num_j": _int_env("VCR_PORTFOLIO_J", 1),
    "portfolio_num_i": _int_env("VCR_PORTFOLIO_I", 6),
    "risk_control": {
        "enable_nv": False,
        "enable_dd": _bool_env("VCR_ENABLE_DD", False),
        "nv_warn": 0.9,
        "nv_danger": 0.8,
        "nv_clear": 0.5,
        "warn_dd": _float_env("VCR_WARN_DD", -0.05),
        "danger_dd": _float_env("VCR_DANGER_DD", -0.08),
        "lock_dd": _float_env("VCR_LOCK_DD", -0.12),
        "nv_ratio_normal": 1.0,
        "nv_ratio_warning": 0.8,
        "nv_ratio_danger": 0.5,
        "nv_ratio_clear": 0.3,
        "dd_ratio_normal": 1.0,
        "dd_ratio_warning": _float_env("VCR_DD_RATIO_WARNING", 0.8),
        "dd_ratio_danger": _float_env("VCR_DD_RATIO_DANGER", 0.5),
        "dd_ratio_lock": _float_env("VCR_DD_RATIO_LOCK", 0.3),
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

    index_code = str(os.environ.get("VCR_INDEX_CODE", "000001.SH")).strip() or "000001.SH"
    index_df = read_index_cached(
        index_code,
        pd.DataFrame(),
        start_date=start_date,
        end_date=end_date,
        columns=["trade_date", "close", "volume", "amount", "high", "low", "open"],
    )
    if index_df is None or index_df.empty:
        raise ValueError(f"index data empty for timing filter: stock_code={stock_code}")
    if "trade_date" not in index_df.columns or "close" not in index_df.columns:
        raise ValueError(f"index data missing columns: {index_df.columns.tolist()}")

    index_df = index_df.copy()
    index_df["trade_date"] = pd.to_datetime(index_df["trade_date"], errors="raise").dt.normalize()
    index_df = index_df.sort_values("trade_date", kind="mergesort")
    index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
    ret_s = index_df["close"].pct_change(10)
    ret_l = index_df["close"].pct_change(20)
    index_df["time_ok"] = (
        (ret_s > _float_env("VCR_IDX_RET10_MIN", 0.0))
        & (ret_l > _float_env("VCR_IDX_RET20_MIN", 0.0))
    ).fillna(False).astype(bool)
    return index_df


def build_board_time_ok(board_code: str) -> pd.DataFrame:
    from config import get_config
    from data import compute_trade_date_offset

    board_code = str(board_code or "").strip()
    if not board_code:
        raise ValueError("board_code 不能为空，请在 STRATEGY_META['board_index_code'] 配置。")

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
    if "trade_date" not in idx_df.columns or "close" not in idx_df.columns:
        raise ValueError(f"板块指数缺少必要列: {idx_df.columns.tolist()}")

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

    df["ret_1"] = df["close"].pct_change(1)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(8)
    df["vol_ma"] = df["volume"].rolling(30, min_periods=30).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma"]).replace([np.inf, -np.inf], np.nan)
    df["ma_fast"] = df["close"].rolling(20, min_periods=20).mean()
    df["ma_fast_slope"] = df["ma_fast"] - df["ma_fast"].shift(3)
    df["range_pct"] = (df["high"] - df["low"]) / df["close"]

    delta = df["close"].diff()
    gain = delta.clip(lower=0).rolling(6, min_periods=6).mean()
    loss = (-delta.clip(upper=0)).rolling(6, min_periods=6).mean()
    rs = gain / loss
    df["rsi_6"] = 100 - (100 / (1 + rs))

    candle_range = (df["high"] - df["low"]).replace(0, np.nan)
    lower_shadow = (df[["open", "close"]].min(axis=1) - df["low"]).clip(lower=0)
    upper_shadow = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0)
    df["lower_shadow_pct"] = lower_shadow / candle_range
    df["upper_shadow_pct"] = upper_shadow / candle_range
    df["close_pos"] = (df["close"] - df["low"]) / candle_range

    rsi_score = ((60 - df["rsi_6"]) / 60.0).clip(lower=0.0, upper=1.0)
    score_raw = (
        (-df["ret_1"])
        + _float_env("VCR_SCORE_VOL", 0.6) * (df["vol_ratio"] - 1.0)
        - _float_env("VCR_SCORE_RANGE", 1.8) * df["range_pct"]
        + _float_env("VCR_SCORE_RSI", 0.1) * rsi_score
        + _float_env("VCR_SCORE_CLOSEPOS", 0.15) * df["close_pos"].clip(lower=0.0, upper=1.0)
        + _float_env("VCR_SCORE_LS", 0.12) * df["lower_shadow_pct"].clip(lower=0.0, upper=0.4)
        - _float_env("VCR_SCORE_US", 0.10) * df["upper_shadow_pct"].clip(lower=0.0, upper=0.4)
    )
    df["score"] = score_raw.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)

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

    shadow_ok = df["lower_shadow_pct"] >= _float_env("VCR_LOWER_SHADOW_MIN", 0.0)
    closepos_ok = df["close_pos"] >= _float_env("VCR_CLOSE_POS_MIN", 0.0)
    upper_ok = df["upper_shadow_pct"] <= _float_env("VCR_UPPER_SHADOW_MAX", 1.0)
    rsi_ok = df["rsi_6"] <= _float_env("VCR_RSI6_MAX", 100.0)
    buy_cond = (
        (df["ret_1"] < _float_env("VCR_RET1_MAX", -0.03))
        & (df["ret_1"] > _float_env("VCR_RET1_MIN", -0.10))
        & (df["vol_ratio"] > _float_env("VCR_VOL_RATIO_MIN", 1.3))
        & (df["close"] > df["ma_fast"] * _float_env("VCR_CLOSE_MA_FAST_MIN", 1.0))
        & (df["ma_fast_slope"] > _float_env("VCR_MA_FAST_SLOPE_MIN", 0.0))
        & (df["range_pct"] > _float_env("VCR_RANGE_MIN", 0.01))
        & (df["range_pct"] < _float_env("VCR_RANGE_MAX", 0.20))
        & shadow_ok
        & closepos_ok
        & upper_ok
        & rsi_ok
    )

    hold_days = _int_env("VCR_HOLD_DAYS", 0)
    time_exit = buy_cond.shift(hold_days) if hold_days > 0 else pd.Series(False, index=df.index)
    sell_cond = (
        (df["ret_1"] > _float_env("VCR_TP1", 0.0))
        | (df["ret_5"] > _float_env("VCR_TP5", 0.04))
        | (df["close"] < df["ma_fast"] * _float_env("VCR_STOP_MA_FAST_MIN", 1.0))
        | (df["ret_1"] < _float_env("VCR_SL1", -0.08))
        | time_exit
    )
    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)

    _ = timing_ok
    df = apply_guardrails(df, buy_cond, sell_cond, STRATEGY_META["sort_spec"])
    return df
