from __future__ import annotations

from data.timing_readers import (
    create_board_member_cache,
    get_all_board_codes,
    get_board_members,
    read_board_index_for_timing,
    read_index_for_timing,
)

from functools import lru_cache

import numpy as np
import pandas as pd

from core.constants import (
    COL_STOCK_CODE,
    DIRECTION_BUY,
    DIRECTION_NONE,
    DIRECTION_SELL,
    LIMIT_UP_PERCENT_BEIJING,
    LIMIT_UP_PERCENT_CYTECH,
    LIMIT_UP_PERCENT_ST,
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
from trading.market_rules import (
    infer_limit_percent_series,
    is_st_name,
    is_st_stock,
    resolve_main_limit_percent,
)
from core.market_timing import (
    align_timing_signal,
    apply_timing_filter,
)
from core.timing_flags import coerce_timing_flag_series
from strategies.factory import create_strategy_class
from strategies.validation import validate_sort_spec_columns


STRATEGY_META = {
    "sort_spec": ["-score"],
    "use_index_timing": True,
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "portfolio_num_j": 1,
    "portfolio_num_i": 3,
    "risk_control": {
        "enable_nv": False,
        "enable_dd": True,
        "nv_warn": 0.9,
        "nv_danger": 0.8,
        "nv_clear": 0.5,
        "warn_dd": -0.065,
        "danger_dd": -0.12,
        "lock_dd": -0.18,
        "nv_ratio_normal": 1.0,
        "nv_ratio_warning": 0.8,
        "nv_ratio_danger": 0.5,
        "nv_ratio_clear": 0.3,
        "dd_ratio_normal": 1.0,
        "dd_ratio_warning": 0.72,
        "dd_ratio_danger": 0.48,
        "dd_ratio_lock": 0.22,
    },
}


def _finalize_signals(df: pd.DataFrame, buy_cond: pd.Series, sell_cond: pd.Series) -> pd.DataFrame:
    from config import get_config

    cfg = get_config()
    buy_raw = pd.Series(buy_cond, index=df.index, copy=False).fillna(False).to_numpy(dtype=bool, copy=False)
    sell_raw = pd.Series(sell_cond, index=df.index, copy=False).fillna(False).to_numpy(dtype=bool, copy=False)

    open_arr = df["open"].to_numpy(dtype="float64", copy=False)
    close_arr = df["close"].to_numpy(dtype="float64", copy=False)
    next_open_arr = np.empty(len(df), dtype="float64")
    if len(df) > 0:
        next_open_arr[:-1] = open_arr[1:]
        next_open_arr[-1] = np.nan
    prev_close_arr = close_arr.copy()
    prev_close_arr[prev_close_arr == 0.0] = np.nan
    next_open_chg_pct = (next_open_arr / prev_close_arr - 1.0) * 100.0

    code_series = df[COL_STOCK_CODE]
    name_series = df["stock_name"] if "stock_name" in df.columns else None
    base_main_pct = resolve_main_limit_percent(cfg=cfg)
    single_stock = len(df) <= 1 or code_series.eq(code_series.iloc[0]).all()
    if single_stock:
        code_val = str(code_series.iloc[0]).strip().upper() if len(code_series) else ""
        code_no_suffix = code_val.split(".")[0]
        name_val = str(name_series.iloc[0]) if name_series is not None and len(name_series) else None
        if code_val.endswith(".BJ") or code_no_suffix.startswith("BJ"):
            limit_pct = LIMIT_UP_PERCENT_BEIJING
        elif code_no_suffix.startswith(("688", "689", "300", "301")):
            limit_pct = LIMIT_UP_PERCENT_CYTECH
        elif code_val and (is_st_stock(code_val) or is_st_name(name_val)):
            limit_pct = LIMIT_UP_PERCENT_ST
        else:
            limit_pct = float(base_main_pct)
    else:
        limit_pct = infer_limit_percent_series(
            code_series.astype(str),
            base_main_pct=base_main_pct,
            name_series=name_series,
        ).to_numpy(dtype="float64", copy=False)

    next_up_limit_ok = next_open_chg_pct < limit_pct
    buy_trade = np.logical_and(buy_raw, next_up_limit_ok)

    df[RISK_COL_NEXT_UP_LIMIT_OK] = next_up_limit_ok
    df[SIGNAL_COL_BUY_RAW] = buy_raw
    df[SIGNAL_COL_SELL_RAW] = sell_raw
    df[SIGNAL_COL_BUY] = buy_trade
    df[SIGNAL_COL_SELL] = sell_raw
    direction_arr = np.full(len(df), DIRECTION_NONE, dtype=object)
    direction_arr[buy_trade] = DIRECTION_BUY
    direction_arr[sell_raw] = DIRECTION_SELL
    df[SIGNAL_COL_DIRECTION] = direction_arr
    return df


def _apply_guardrails(df: pd.DataFrame, buy_cond: pd.Series, sell_cond: pd.Series, sort_spec) -> pd.DataFrame:
    df = _finalize_signals(df, buy_cond, sell_cond)
    validate_sort_spec_columns(df, sort_spec)
    return df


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
            cfg=cfg,
        )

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
    index_df["ma13"] = index_df["close"].rolling(13, min_periods=13).mean()
    index_df["ma55"] = index_df["close"].rolling(55, min_periods=55).mean()
    index_df["ret3"] = index_df["close"].pct_change(3)
    index_df["ret8"] = index_df["close"].pct_change(8)
    index_df["ma55_slope"] = index_df["ma55"] - index_df["ma55"].shift(5)
    idx_signal = (
        ((index_df["close"] > index_df["ma55"]) & (index_df["ma13"] > index_df["ma55"] * 0.995))
        | ((index_df["ret3"] > 0.035) & (index_df["ret8"] > 0.0))
    )
    index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
    return index_df


def build_board_time_ok(board_code: str) -> pd.DataFrame:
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
    if "trade_date" not in idx_df.columns or "close" not in idx_df.columns:
        raise ValueError(f"board index data missing columns: {idx_df.columns.tolist()}")

    idx_df = idx_df.copy()
    idx_df["trade_date"] = pd.to_datetime(idx_df["trade_date"], errors="raise").dt.normalize()
    idx_df = idx_df.sort_values("trade_date", kind="mergesort")
    idx_df["close"] = pd.to_numeric(idx_df["close"], errors="raise")
    idx_df["ma10"] = idx_df["close"].rolling(10, min_periods=10).mean()
    idx_df["ma40"] = idx_df["close"].rolling(40, min_periods=40).mean()
    idx_df["board_time_ok"] = (idx_df["ma10"] > idx_df["ma40"]).fillna(False).astype(bool)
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

    df["prev_close"] = df["close"].shift(1)
    df["ma10"] = df["close"].rolling(10, min_periods=10).mean()
    df["ma20"] = df["close"].rolling(20, min_periods=20).mean()
    df["ma60"] = df["close"].rolling(60, min_periods=60).mean()
    df["ma120"] = df["close"].rolling(120, min_periods=120).mean()
    df["ret_1"] = df["close"].pct_change(1)
    df["ret_2"] = df["close"].pct_change(2)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_20"] = df["close"].pct_change(20)
    df["ret_60"] = df["close"].pct_change(60)
    df["gap_pct"] = df["open"] / df["prev_close"] - 1.0
    df["intraday_ret"] = df["close"] / df["open"] - 1.0
    df["dev20"] = df["close"] / df["ma20"] - 1.0
    df["low_dev20"] = df["low"] / df["ma20"] - 1.0
    df["vol_ma20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma20"]).replace([np.inf, -np.inf], np.nan)
    df["range_pct"] = (df["high"] - df["low"]) / df["close"]

    candle_range = (df["high"] - df["low"]).replace(0, np.nan)
    df["close_pos"] = (df["close"] - df["low"]) / candle_range
    df["upper_shadow_pct"] = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0) / candle_range
    df["body_pct"] = (df["close"] - df["open"]).abs() / candle_range

    df["shock_ret"] = df["ret_1"].shift(1)
    df["shock_range"] = df["range_pct"].shift(1)
    df["shock_vol"] = df["vol_ratio"].shift(1)
    df["shock_low_dev"] = df["low_dev20"].shift(1)
    df["shock_close_pos"] = df["close_pos"].shift(1)
    df["shock_high"] = df["high"].shift(1)
    df["shock_low"] = df["low"].shift(1)

    reclaim_strength = (df["close"] / df["shock_high"] - 1.0).clip(lower=-0.08, upper=0.10)
    shock_depth = (-df["shock_ret"]).clip(lower=0.0, upper=0.08)
    trend_score = (df["ma20"] / df["ma60"] - 1.0).clip(lower=-0.08, upper=0.25)
    rebound_body = df["intraday_ret"].clip(lower=-0.04, upper=0.12)
    close_quality = df["close_pos"].clip(lower=0.0, upper=1.0)
    vol_score = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=3.0)
    anti_extension = (-df["ret_5"].clip(lower=0.0, upper=0.22))
    raw_score = (
        1.0 * reclaim_strength
        + 0.9 * shock_depth
        + 0.9 * trend_score
        + 0.8 * rebound_body
        + 0.7 * close_quality
        + 0.35 * vol_score
        + 0.35 * anti_extension
    )
    df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)

    use_index_timing = bool(STRATEGY_META.get("use_index_timing", False))
    use_board_timing = bool(STRATEGY_META.get("use_board_timing", False))
    require_board_member = bool(STRATEGY_META.get("require_board_member", False))
    apply_now = False

    raw_board = STRATEGY_META.get("board_index_codes", STRATEGY_META.get("board_index_code", ""))
    if isinstance(raw_board, str):
        board_codes = [s.strip() for s in raw_board.split(",") if s.strip()]
    elif isinstance(raw_board, (list, tuple)):
        board_codes = [str(s).strip() for s in raw_board if str(s).strip()]
    else:
        board_codes = []
    board_codes = list(dict.fromkeys(board_codes))

    if not board_codes and (use_board_timing or require_board_member):
        board_codes = list(get_all_board_codes(cache=create_board_member_cache()))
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
                members = get_board_members(code, cache=create_board_member_cache())
            except Exception as e:
                raise RuntimeError(f"failed to load board members: {code}: {e}") from e
            if require_board_member:
                member_mask = df["stock_code"].astype(str).str.upper().isin(members)
            else:
                member_mask = pd.Series(True, index=df.index)

            if use_board_timing:
                board_df = build_board_time_ok(code)
                idx_series = pd.Series(
                    coerce_timing_flag_series(
                        board_df["board_time_ok"],
                        column_name="board_time_ok",
                    ).to_numpy(dtype=bool),
                    index=board_df["trade_date"],
                )
                time_mask = align_timing_signal(idx_series, df)
            else:
                time_mask = pd.Series(True, index=df.index)

            board_member_ok |= member_mask
            board_time_ok |= time_mask

        df["board_member_ok"] = board_member_ok
        df["board_time_ok"] = board_time_ok

    trend_ok = (
        (df["ma20"] > df["ma60"] * 0.995)
        & (df["ma60"] > df["ma120"] * 0.94)
        & (df["ret_60"] > -0.02)
    )
    prior_shock = (
        (df["shock_ret"] <= -0.026)
        & (df["shock_ret"] >= -0.075)
        & (df["shock_range"] >= 0.052)
        & (df["shock_vol"] >= 1.25)
        & (df["shock_low_dev"] >= -0.13)
    )
    reclaim_ok = (
        (df["close"] >= df["shock_high"] * 0.985)
        | ((df["close"] > df["prev_close"] * 1.012) & (df["close_pos"] >= 0.72))
    )
    candle_ok = (
        (df["close"] > df["open"])
        & (df["intraday_ret"] >= 0.008)
        & (df["close_pos"] >= 0.62)
        & (df["upper_shadow_pct"] <= 0.42)
    )
    volume_ok = (df["vol_ratio"] >= 0.85) & (df["vol_ratio"] <= 3.5)
    extension_ok = (df["ret_5"] <= 0.18) & (df["ret_20"] <= 0.60)
    # 入场: 前一日放量冲击下跌后，次日收阳并接近或收复冲击日高点，同时保持中期趋势、成交量和涨幅扩张约束
    buy_cond = trend_ok & prior_shock & reclaim_ok & candle_ok & volume_ok & extension_ok

    time_exit = buy_cond.shift(4)
    take_profit = (df["ret_1"] >= 0.018) | (df["ret_3"] >= 0.044)
    stop_loss = (df["ret_1"] <= -0.044) | ((df["close"] < df["ma20"] * 0.965) & (df["ret_2"] < -0.030))
    fail_reclaim = (df["close"] < df["shock_low"] * 0.995) & (df["ret_3"] < -0.02)
    # 出场: 持有满 4 天，或短线止盈、单日/均线止损、修复失败跌破冲击低点
    sell_cond = time_exit | take_profit | stop_loss | fail_reclaim

    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)
    _ = timing_ok

    return _apply_guardrails(df, buy_cond, sell_cond, STRATEGY_META["sort_spec"])


Strategy = create_strategy_class(
    trade_function=trade_function,
    strategy_meta=STRATEGY_META,
    build_time_ok=build_time_ok,
    build_board_time_ok=build_board_time_ok,
)
