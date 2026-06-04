from __future__ import annotations

from data.timing_readers import (
    create_board_member_cache,
    get_all_board_codes,
    get_board_members,
    read_board_index_for_timing,
    read_index_for_timing,
)

import logging
from collections import Counter
from functools import lru_cache

import numpy as np
import pandas as pd

from trading.market_rules import infer_limit_percent_series, resolve_main_limit_percent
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
from strategies.templates.guardrails import apply_guardrails
from strategies.factory import create_strategy_class


logger = logging.getLogger(__name__)


STRATEGY_META = {
    "sort_spec": ["-score"],
    "use_index_timing": True,
    "use_board_timing": True,
    "board_index_codes": [],
    "require_board_member": True,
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


# 日线近似版参数：
# - t 日识别“强势股回踩”
# - t+1 日收盘确认“板块位居前 2 且个股企稳”
# - 订单在 t+2 日开盘成交
PARAMS = {
    "index_code": "000001.SH",
    "index_ret20_min": -0.02,
    "index_ret60_min": -0.05,
    "board_top_n": 2,
    "board_ret1_weight": 1.0,
    "board_ret3_weight": 0.35,
    "board_intraday_weight": 0.35,
    "board_ret1_min": 0.01,
    "board_intraday_min": 0.0,
    "limitup_lookback": 30,
    "limitup_min_count": 1,
    "limitup_tol": 0.004,
    "trend_ret20_min": 0.10,
    "trend_ret60_min": 0.20,
    "pullback_from_high_min": -0.16,
    "pullback_from_high_max": -0.02,
    "near_ma5_tol": 0.028,
    "near_ma10_tol": 0.032,
    "ma20_guard_min": -0.03,
    "confirm_strength_min": 0.01,
    "confirm_close_pos_min": 0.60,
    "confirm_ret1_min": 0.0,
    "hold_days": 2,
    "take_profit_ret3": 0.06,
    "take_profit_ma5_dev": 0.06,
    "stop_loss_ret2": -0.05,
    "stop_loss_ma10_dev": -0.05,
}

def _board_strength_snapshot_params() -> tuple[int, float, float, float, float, float]:
    return (
        int(PARAMS["board_top_n"]),
        float(PARAMS["board_ret1_weight"]),
        float(PARAMS["board_ret3_weight"]),
        float(PARAMS["board_intraday_weight"]),
        float(PARAMS["board_ret1_min"]),
        float(PARAMS["board_intraday_min"]),
    )


def _resolve_window(stock_code: str) -> tuple[str, str]:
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
    return start_date, end_date


def _prepare_board_df(idx_df: pd.DataFrame) -> pd.DataFrame:
    if idx_df is None or idx_df.empty:
        raise ValueError("板块指数数据为空")
    idx_df = idx_df.copy()
    idx_df["trade_date"] = pd.to_datetime(idx_df["trade_date"], errors="raise").dt.normalize()
    idx_df = idx_df.sort_values("trade_date", kind="mergesort")
    idx_df = idx_df.drop_duplicates(subset=["trade_date"], keep="last").reset_index(drop=True)
    idx_df["close"] = pd.to_numeric(idx_df["close"], errors="raise")
    idx_df["open"] = pd.to_numeric(idx_df["open"], errors="raise")
    return idx_df


def _log_board_snapshot_load_issues(
    *,
    start_date: str,
    end_date: str,
    total_boards: int,
    failed_boards: list[tuple[str, str]],
    all_df: pd.DataFrame,
) -> None:
    if not failed_boards:
        return

    reason_counts = dict(sorted(Counter(reason for _, reason in failed_boards).items(), key=lambda item: item[0]))
    sample = ", ".join(f"{code}:{reason}" for code, reason in failed_boards[:5])
    coverage = (
        all_df.groupby("trade_date", sort=False)["board_code"].nunique().astype(int)
        if not all_df.empty
        else pd.Series(dtype=int)
    )
    coverage_summary = ""
    if not coverage.empty:
        coverage_summary = (
            f" coverage[min/median/max]={int(coverage.min())}/{int(coverage.median())}/{int(coverage.max())}"
        )

    logger.warning(
        "board_strength_snapshot_partial window=%s..%s success=%d/%d failed=%d reasons=%s%s sample=%s",
        start_date,
        end_date,
        total_boards - len(failed_boards),
        total_boards,
        len(failed_boards),
        reason_counts,
        coverage_summary,
        sample or "n/a",
    )


@lru_cache(maxsize=8)
def _load_board_strength_snapshot(
    start_date: str,
    end_date: str,
    board_top_n: int,
    board_ret1_weight: float,
    board_ret3_weight: float,
    board_intraday_weight: float,
    board_ret1_min: float,
    board_intraday_min: float,
) -> pd.DataFrame:
    rows: list[pd.DataFrame] = []
    failed_boards: list[tuple[str, str]] = []
    board_codes = tuple(get_all_board_codes(cache=create_board_member_cache()))
    total_boards = len(board_codes)
    for board_code in board_codes:
        try:
            idx_df = read_board_index_for_timing(
                board_code,
                pd.DataFrame(),
                start_date=start_date,
                end_date=end_date,
                columns=["trade_date", "open", "close"],
                cfg=cfg,
            )
        except Exception as exc:
            failed_boards.append((board_code, f"read:{type(exc).__name__}"))
            continue
        if idx_df is None or idx_df.empty:
            failed_boards.append((board_code, "empty"))
            continue
        try:
            idx_df = _prepare_board_df(idx_df)
        except Exception as exc:
            failed_boards.append((board_code, f"prepare:{type(exc).__name__}"))
            continue
        idx_df["ret_1"] = idx_df["close"].pct_change(1)
        idx_df["ret_3"] = idx_df["close"].pct_change(3)
        idx_df["intraday_ret"] = idx_df["close"] / idx_df["open"] - 1.0
        idx_df["board_score"] = (
            board_ret1_weight * idx_df["ret_1"]
            + board_ret3_weight * idx_df["ret_3"]
            + board_intraday_weight * idx_df["intraday_ret"]
        )
        keep = idx_df[["trade_date", "ret_1", "ret_3", "intraday_ret", "board_score"]].copy()
        keep = keep.dropna(subset=["trade_date", "board_score"]).copy()
        if keep.empty:
            failed_boards.append((board_code, "no_score_rows"))
            continue
        keep["board_code"] = board_code
        rows.append(keep)

    if not rows:
        sample = ", ".join(f"{code}:{reason}" for code, reason in failed_boards[:5])
        raise ValueError(
            "无法构建板块强度快照：全部板块读取失败"
            f" failed={len(failed_boards)}/{total_boards} sample={sample or 'n/a'}"
        )

    all_df = pd.concat(rows, ignore_index=True)
    all_df = all_df.sort_values(["trade_date", "board_score", "board_code"], ascending=[True, False, True], kind="mergesort")
    _log_board_snapshot_load_issues(
        start_date=start_date,
        end_date=end_date,
        total_boards=total_boards,
        failed_boards=failed_boards,
        all_df=all_df,
    )
    all_df["board_rank"] = (
        all_df.groupby("trade_date", sort=False)["board_score"]
        .rank(ascending=False, method="first")
        .astype(float)
    )
    all_df["board_time_ok"] = (
        (all_df["board_rank"] <= float(board_top_n))
        & (all_df["ret_1"] >= float(board_ret1_min))
        & (all_df["intraday_ret"] >= float(board_intraday_min))
    ).fillna(False).astype(bool)
    return all_df.reset_index(drop=True)


def build_time_ok(stock_code: str) -> pd.DataFrame:
    start_date, end_date = _resolve_window(stock_code)
    index_df = read_index_for_timing(
        str(PARAMS["index_code"]),
        pd.DataFrame(),
        start_date=start_date,
        end_date=end_date,
        columns=["trade_date", "close", "volume", "amount", "high", "low", "open"],
        cfg=cfg,
    )
    if index_df is None or index_df.empty:
        raise ValueError(f"index data empty for timing filter: stock_code={stock_code}")

    index_df = index_df.copy()
    index_df["trade_date"] = pd.to_datetime(index_df["trade_date"], errors="raise").dt.normalize()
    index_df = index_df.sort_values("trade_date", kind="mergesort")
    index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
    index_df["ma20"] = index_df["close"].rolling(20, min_periods=20).mean()
    index_df["ma60"] = index_df["close"].rolling(60, min_periods=60).mean()
    index_df["ret20"] = index_df["close"].pct_change(20)
    index_df["ret60"] = index_df["close"].pct_change(60)
    index_df["time_ok"] = (
        (index_df["close"] > index_df["ma60"])
        & (index_df["ma20"] > index_df["ma60"])
        & (index_df["ret20"] > float(PARAMS["index_ret20_min"]))
        & (index_df["ret60"] > float(PARAMS["index_ret60_min"]))
    ).fillna(False).astype(bool)
    return index_df


def build_board_time_ok(board_code: str) -> pd.DataFrame:
    board_code = str(board_code or "").strip()
    if not board_code:
        raise ValueError("board_code 不能为空")
    start_date, end_date = _resolve_window(board_code)
    snapshot = _load_board_strength_snapshot(
        start_date,
        end_date,
        *_board_strength_snapshot_params(),
    )
    board_df = snapshot.loc[snapshot["board_code"] == board_code, ["trade_date", "board_time_ok"]].copy()
    if board_df.empty:
        raise ValueError(f"板块强度快照缺少板块: {board_code}")
    board_df["time_ok"] = board_df["board_time_ok"].astype(bool)
    return board_df[["trade_date", "time_ok", "board_time_ok"]]


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df = normalize_columns(df)
    df = parse_trade_date(df)
    df = df.sort_values(by="trade_date", kind="mergesort").reset_index(drop=True)

    validate_no_duplicate_dates(df)
    validate_required_columns(df)

    base_main_pct = resolve_main_limit_percent()
    name_series = df["stock_name"] if "stock_name" in df.columns else None
    limit_pct_percent = infer_limit_percent_series(
        df["stock_code"].astype(str),
        base_main_pct=base_main_pct,
        name_series=name_series,
    )
    limit_pct = limit_pct_percent / 100.0

    df["ma5"] = df["close"].rolling(5, min_periods=5).mean()
    df["ma10"] = df["close"].rolling(10, min_periods=10).mean()
    df["ma20"] = df["close"].rolling(20, min_periods=20).mean()
    df["ma60"] = df["close"].rolling(60, min_periods=60).mean()
    df["ret_1"] = df["close"].pct_change(1)
    df["ret_2"] = df["close"].pct_change(2)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_20"] = df["close"].pct_change(20)
    df["ret_60"] = df["close"].pct_change(60)
    df["rolling_high_20"] = df["high"].rolling(20, min_periods=20).max()
    df["pullback_from_high_20"] = df["close"] / df["rolling_high_20"] - 1.0
    df["dist_ma5"] = df["close"] / df["ma5"] - 1.0
    df["dist_ma10"] = df["close"] / df["ma10"] - 1.0
    df["dist_ma20"] = df["close"] / df["ma20"] - 1.0
    df["trend_spread"] = df["ma10"] / df["ma20"] - 1.0
    df["vol_ma20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma20"]).replace([np.inf, -np.inf], np.nan)

    candle_range = (df["high"] - df["low"]).replace(0, np.nan)
    df["close_pos"] = ((df["close"] - df["low"]) / candle_range).clip(lower=0.0, upper=1.0)
    df["confirm_strength"] = df["close"] / df["open"] - 1.0

    prev_close = df["close"].shift(1)
    df["limit_touch"] = (df["high"] / prev_close - 1.0 >= (limit_pct - float(PARAMS["limitup_tol"]))).fillna(False)
    df["limitup_gene_count"] = (
        df["limit_touch"]
        .shift(1)
        .rolling(int(PARAMS["limitup_lookback"]), min_periods=1)
        .sum()
    )

    near_ma = (
        (df["dist_ma5"].abs() <= float(PARAMS["near_ma5_tol"]))
        | (df["dist_ma10"].abs() <= float(PARAMS["near_ma10_tol"]))
    )
    trend_ok = (
        (df["ma10"] > df["ma20"])
        & (df["ma20"] > df["ma60"])
        & (df["ret_20"] >= float(PARAMS["trend_ret20_min"]))
        & (df["ret_60"] >= float(PARAMS["trend_ret60_min"]))
        & (df["trend_spread"] > 0.0)
    )
    pullback_ok = (
        (df["pullback_from_high_20"] >= float(PARAMS["pullback_from_high_min"]))
        & (df["pullback_from_high_20"] <= float(PARAMS["pullback_from_high_max"]))
        & (df["dist_ma20"] >= float(PARAMS["ma20_guard_min"]))
    )
    setup_raw = (
        trend_ok
        & near_ma
        & pullback_ok
        & (df["limitup_gene_count"] >= float(PARAMS["limitup_min_count"]))
    )

    setup_prev = setup_raw.shift(1)
    setup_prev = setup_prev.where(setup_prev.notna(), False).astype(bool)
    confirm_ok = (
        (df["confirm_strength"] >= float(PARAMS["confirm_strength_min"]))
        & (df["close_pos"] >= float(PARAMS["confirm_close_pos_min"]))
        & (df["ret_1"] >= float(PARAMS["confirm_ret1_min"]))
        & (~df["limit_touch"])
    )
    buy_cond = (setup_prev & confirm_ok).fillna(False)

    setup_pullback = (-df["pullback_from_high_20"].shift(1)).clip(lower=0.0, upper=0.20)
    setup_limitup = df["limitup_gene_count"].clip(lower=0.0, upper=3.0)
    trend_score = df["ret_60"].clip(lower=-0.2, upper=1.0)
    confirm_score = df["confirm_strength"].clip(lower=-0.03, upper=0.08)
    close_score = df["close_pos"].clip(lower=0.0, upper=1.0)
    near_score = (
        1.0
        - np.minimum(df["dist_ma5"].shift(1).abs(), df["dist_ma10"].shift(1).abs()).clip(lower=0.0, upper=0.08) / 0.08
    ).clip(lower=0.0, upper=1.0)
    raw_score = (
        0.8 * setup_limitup
        + 1.0 * trend_score
        + 0.8 * setup_pullback
        + 0.7 * confirm_score
        + 0.5 * close_score
        + 0.4 * near_score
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
                raise RuntimeError(f"读取板块成分失败: {code}: {e}") from e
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

    time_exit = buy_cond.shift(int(PARAMS["hold_days"]))
    time_exit = time_exit.where(time_exit.notna(), False).astype(bool)
    take_profit = (
        (df["ret_3"] >= float(PARAMS["take_profit_ret3"]))
        | (df["close"] / df["ma5"] - 1.0 >= float(PARAMS["take_profit_ma5_dev"]))
    )
    stop_loss = (
        (df["ret_2"] <= float(PARAMS["stop_loss_ret2"]))
        | (df["close"] / df["ma10"] - 1.0 <= float(PARAMS["stop_loss_ma10_dev"]))
        | (df["close"] < df["ma20"])
    )
    sell_cond = (time_exit | take_profit | stop_loss).fillna(False)

    _ = timing_ok
    df = apply_guardrails(df, buy_cond, sell_cond, STRATEGY_META["sort_spec"])
    return df

Strategy = create_strategy_class(
    trade_function=trade_function,
    strategy_meta=STRATEGY_META,
    build_time_ok=build_time_ok,
    build_board_time_ok=build_board_time_ok,
)
