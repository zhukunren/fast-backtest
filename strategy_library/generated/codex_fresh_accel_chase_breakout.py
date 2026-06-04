from __future__ import annotations

from data.timing_readers import (
    create_board_member_cache,
    get_board_members,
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
    align_timing_signal,
    apply_timing_filter,
)
from core.timing_flags import coerce_timing_flag_series
from strategies.factory import create_strategy_class
from strategies.templates.guardrails import apply_guardrails


STRATEGY_META = {
    "sort_spec": ["-score"],
    "use_index_timing": True,
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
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
    index_df["open"] = pd.to_numeric(index_df["open"], errors="raise")
    index_df["high"] = pd.to_numeric(index_df["high"], errors="raise")
    index_df["low"] = pd.to_numeric(index_df["low"], errors="raise")
    index_df["ma20"] = index_df["close"].rolling(20, min_periods=20).mean()
    index_df["mom5"] = index_df["close"].pct_change(5)
    index_df["ret1"] = index_df["close"].pct_change(1)
    idx_range = (index_df["high"] - index_df["low"]).replace(0, np.nan)
    idx_body = ((index_df["close"] - index_df["open"]) / idx_range).replace([np.inf, -np.inf], np.nan)
    idx_signal = (
        ((index_df["mom5"] > 0.025) | ((index_df["ret1"] > 0.006) & (idx_body > 0.20)))
        & (index_df["close"] > index_df["ma20"])
    )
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
    idx_df["board_time_ok"] = (idx_df["close"] > idx_df["ma20"]) & (idx_df["ma20"] > idx_df["ma60"])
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
    df = df.copy()
    df = normalize_columns(df)
    df = parse_trade_date(df)
    df = df.sort_values(by="trade_date", kind="mergesort").reset_index(drop=True)

    validate_no_duplicate_dates(df)
    validate_required_columns(df)

    # Indicators: only current and past bars are used.
    df["ret_1"] = df["close"].pct_change(1)
    df["ret_2"] = df["close"].pct_change(2)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_10"] = df["close"].pct_change(10)
    df["ret_20"] = df["close"].pct_change(20)
    df["prev_ret_1"] = df["ret_1"].shift(1)

    df["ma5"] = df["close"].rolling(5, min_periods=5).mean()
    df["ma10"] = df["close"].rolling(10, min_periods=10).mean()
    df["ma20"] = df["close"].rolling(20, min_periods=20).mean()
    df["ma60"] = df["close"].rolling(60, min_periods=60).mean()

    df["high_20_prior"] = df["high"].shift(1).rolling(20, min_periods=20).max()
    df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma_20"]).replace([np.inf, -np.inf], np.nan)

    candle_range = (df["high"] - df["low"]).replace(0, np.nan)
    df["close_pos"] = ((df["close"] - df["low"]) / candle_range).replace([np.inf, -np.inf], np.nan)
    df["body_pct"] = ((df["close"] - df["open"]) / candle_range).replace([np.inf, -np.inf], np.nan)
    upper_shadow = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0)
    df["upper_shadow_pct"] = (upper_shadow / candle_range).replace([np.inf, -np.inf], np.nan)

    # TopN ranking favors continuation strength, clean closes, and confirmed volume.
    raw_score = (
        2.0 * df["ret_3"].clip(lower=-0.5, upper=1.0)
        + 1.6 * df["ret_5"].clip(lower=-0.5, upper=1.2)
        + 0.8 * df["ret_20"].clip(lower=-0.8, upper=2.0)
        + 0.25 * df["vol_ratio"].clip(lower=0.0, upper=5.0)
        + 0.9 * df["close_pos"].clip(lower=0.0, upper=1.0)
        - 0.5 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
    )
    df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)

    use_index_timing = bool(STRATEGY_META.get("use_index_timing", False))
    apply_now = False
    _timing_ok = apply_timing_filter(
        df,
        build_time_ok=build_time_ok,
        use_index_timing=use_index_timing,
        apply_filter=apply_now,
    )

    raw_board = STRATEGY_META.get("board_index_codes", STRATEGY_META.get("board_index_code", ""))
    if isinstance(raw_board, str):
        board_codes = [s.strip() for s in raw_board.split(",") if s.strip()]
    elif isinstance(raw_board, (list, tuple)):
        board_codes = [str(s).strip() for s in raw_board if str(s).strip()]
    else:
        board_codes = []
    board_codes = list(dict.fromkeys(board_codes))

    if apply_now and board_codes:
        board_member_ok = pd.Series(False, index=df.index)
        board_time_ok = pd.Series(False, index=df.index)
        for code in board_codes:
            members = get_board_members(code, cache=create_board_member_cache())
            member_mask = df["stock_code"].astype(str).str.upper().isin(members)
            board_df = build_board_time_ok(code)
            idx_series = pd.Series(
                coerce_timing_flag_series(
                    board_df["board_time_ok"],
                    column_name="board_time_ok",
                ).to_numpy(dtype=bool),
                index=board_df["trade_date"],
            )
            time_mask = align_timing_signal(idx_series, df)
            board_member_ok |= member_mask
            board_time_ok |= time_mask
        df["board_member_ok"] = board_member_ok
        df["board_time_ok"] = board_time_ok

    # Chase entry: buy only after active upside acceleration and a 20-day high breakout.
    breakout_ok = df["close"] > df["high_20_prior"]
    trend_ok = (df["close"] > df["ma20"]) & (df["ma5"] > df["ma10"])
    accel_ok = (
        (df["ret_1"] >= 0.09)
        & (df["ret_1"] <= 0.19)
        & (df["ret_3"] >= 0.16)
        & (df["ret_5"] >= 0.22)
        & (df["prev_ret_1"] >= 0.035)
    )
    candle_ok = (
        (df["close_pos"] >= 0.72)
        & (df["body_pct"] >= 0.35)
        & (df["upper_shadow_pct"] <= 0.22)
    )
    volume_ok = df["vol_ratio"] >= 1.2

    raw_buy = breakout_ok & trend_ok & accel_ok & candle_ok & volume_ok
    recent_buy = raw_buy.shift(1).rolling(5, min_periods=1).sum()
    buy_cond = raw_buy & (recent_buy.fillna(0) <= 0)

    time_exit = buy_cond.shift(5, fill_value=False).astype(bool)
    sell_cond = time_exit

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
