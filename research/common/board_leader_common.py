from __future__ import annotations

from functools import lru_cache
from typing import Callable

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
from core.timing_flags import coerce_timing_flag_series
from strategies.templates.guardrails import apply_guardrails


IndicatorBlock = Callable[[pd.DataFrame], None]
ScoreBlock = Callable[[pd.DataFrame], None]
ConditionBlock = Callable[[pd.DataFrame], tuple[pd.Series, pd.Series]]
BoardTimingBuilder = Callable[[str], pd.DataFrame]
IndexTimingBuilder = Callable[[str], pd.DataFrame]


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
        )
    return start_date, end_date


def build_index_time_ok(
    stock_code: str,
    *,
    index_code: str = "399006.SZ",
    ret10_min: float = -0.03,
    ret20_min: float = -0.05,
    ma_fast: int = 20,
    ma_slow: int = 60,
) -> pd.DataFrame:
    start_date, end_date = _resolve_window(stock_code)
    index_df = read_index_cached(
        index_code,
        pd.DataFrame(),
        start_date=start_date,
        end_date=end_date,
        columns=["trade_date", "close", "open", "high", "low", "volume"],
    )
    if index_df is None or index_df.empty:
        raise ValueError(f"index data empty for timing filter: stock_code={stock_code}")

    index_df = index_df.copy()
    index_df["trade_date"] = pd.to_datetime(index_df["trade_date"], errors="raise").dt.normalize()
    index_df = index_df.sort_values("trade_date", kind="mergesort")
    index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
    index_df["ma_fast"] = index_df["close"].rolling(ma_fast, min_periods=ma_fast).mean()
    index_df["ma_slow"] = index_df["close"].rolling(ma_slow, min_periods=ma_slow).mean()
    index_df["ret10"] = index_df["close"].pct_change(10)
    index_df["ret20"] = index_df["close"].pct_change(20)
    index_df["time_ok"] = (
        (index_df["ma_fast"] > index_df["ma_slow"])
        & (index_df["ret10"] > ret10_min)
        & (index_df["ret20"] > ret20_min)
    ).fillna(False).astype(bool)
    return index_df


def _prepare_board_df(idx_df: pd.DataFrame) -> pd.DataFrame:
    if idx_df is None or idx_df.empty:
        raise ValueError("board index data empty")
    idx_df = idx_df.copy()
    idx_df["trade_date"] = pd.to_datetime(idx_df["trade_date"], errors="raise").dt.normalize()
    idx_df = idx_df.sort_values("trade_date", kind="mergesort")
    idx_df = idx_df.drop_duplicates(subset=["trade_date"], keep="last").reset_index(drop=True)
    idx_df["open"] = pd.to_numeric(idx_df["open"], errors="raise")
    idx_df["close"] = pd.to_numeric(idx_df["close"], errors="raise")
    return idx_df


@lru_cache(maxsize=16)
def _load_board_strength_snapshot(
    start_date: str,
    end_date: str,
    score_mode: str,
) -> pd.DataFrame:
    rows: list[pd.DataFrame] = []
    for board_code in sorted(get_all_board_codes(), key=str.casefold):
        try:
            idx_df = read_board_index_cached(
                board_code,
                pd.DataFrame(),
                start_date=start_date,
                end_date=end_date,
                columns=["trade_date", "open", "close"],
            )
        except Exception:
            continue
        if idx_df is None or idx_df.empty:
            continue
        try:
            idx_df = _prepare_board_df(idx_df)
        except Exception:
            continue
        idx_df["ret_1"] = idx_df["close"].pct_change(1)
        idx_df["ret_3"] = idx_df["close"].pct_change(3)
        idx_df["ret_5"] = idx_df["close"].pct_change(5)
        idx_df["ret_10"] = idx_df["close"].pct_change(10)
        idx_df["intraday_ret"] = idx_df["close"] / idx_df["open"] - 1.0
        if score_mode == "thrust":
            board_score = (
                1.40 * idx_df["ret_1"]
                + 0.90 * idx_df["ret_3"]
                + 0.40 * idx_df["intraday_ret"]
            )
        elif score_mode == "steady":
            board_score = (
                0.90 * idx_df["ret_5"]
                + 0.90 * idx_df["ret_10"]
                - 0.25 * idx_df["ret_1"].abs()
                + 0.25 * idx_df["intraday_ret"]
            )
        else:
            board_score = (
                1.10 * idx_df["ret_3"]
                + 0.90 * idx_df["ret_5"]
                + 0.45 * idx_df["ret_10"]
                + 0.25 * idx_df["intraday_ret"]
            )
        keep = idx_df[
            ["trade_date", "ret_1", "ret_3", "ret_5", "ret_10", "intraday_ret"]
        ].copy()
        keep["board_code"] = board_code
        keep["board_score"] = board_score
        rows.append(keep)

    if not rows:
        raise ValueError("failed to build board strength snapshot")

    all_df = pd.concat(rows, ignore_index=True)
    all_df = all_df.dropna(subset=["trade_date", "board_score"]).copy()
    all_df = all_df.sort_values(
        ["trade_date", "board_score", "board_code"],
        ascending=[True, False, True],
        kind="mergesort",
    )
    all_df["board_rank"] = (
        all_df.groupby("trade_date", sort=False)["board_score"]
        .rank(ascending=False, method="first")
        .astype(float)
    )
    return all_df.reset_index(drop=True)


def build_top_board_time_ok_factory(
    *,
    top_n: int = 3,
    score_mode: str = "swing",
    ret_3_min: float = 0.0,
    ret_5_min: float = 0.0,
    intraday_min: float = -0.02,
    score_min: float = -999.0,
) -> BoardTimingBuilder:
    def build_board_time_ok(board_code: str) -> pd.DataFrame:
        board_code = str(board_code or "").strip()
        if not board_code:
            raise ValueError("board_code cannot be empty")
        start_date, end_date = _resolve_window(board_code)
        snapshot = _load_board_strength_snapshot(start_date, end_date, score_mode)
        board_df = snapshot.loc[
            snapshot["board_code"] == board_code,
            [
                "trade_date",
                "board_rank",
                "board_score",
                "ret_1",
                "ret_3",
                "ret_5",
                "ret_10",
                "intraday_ret",
            ],
        ].copy()
        if board_df.empty:
            raise ValueError(f"board strength snapshot missing board: {board_code}")
        board_df["board_time_ok"] = (
            (board_df["board_rank"] <= float(top_n))
            & (board_df["ret_3"] >= ret_3_min)
            & (board_df["ret_5"] >= ret_5_min)
            & (board_df["intraday_ret"] >= intraday_min)
            & (board_df["board_score"] >= score_min)
        ).fillna(False).astype(bool)
        board_df["time_ok"] = board_df["board_time_ok"]
        return board_df[["trade_date", "time_ok", "board_time_ok"]]

    return build_board_time_ok


def run_board_leader_strategy(
    df: pd.DataFrame,
    *,
    strategy_meta: dict,
    build_time_ok: IndexTimingBuilder,
    build_board_time_ok: BoardTimingBuilder,
    indicators_block: IndicatorBlock,
    score_block: ScoreBlock,
    conditions_block: ConditionBlock,
) -> pd.DataFrame:
    df = df.copy()
    df = normalize_columns(df)
    df = parse_trade_date(df)
    df = df.sort_values(by="trade_date", kind="mergesort").reset_index(drop=True)

    validate_no_duplicate_dates(df)
    validate_required_columns(df)

    indicators_block(df)
    score_block(df)

    use_index_timing = bool(strategy_meta.get("use_index_timing", False))
    use_board_timing = bool(strategy_meta.get("use_board_timing", False))
    require_board_member = bool(strategy_meta.get("require_board_member", False))
    apply_now = _should_apply_timing_in_trade_func()

    raw_board = strategy_meta.get("board_index_codes", strategy_meta.get("board_index_code", ""))
    if isinstance(raw_board, str):
        board_codes = [s.strip() for s in raw_board.split(",") if s.strip()]
    elif isinstance(raw_board, (list, tuple)):
        board_codes = [str(s).strip() for s in raw_board if str(s).strip()]
    else:
        board_codes = []
    board_codes = list(dict.fromkeys(board_codes))

    if not board_codes and (use_board_timing or require_board_member):
        board_codes = sorted(get_all_board_codes(), key=str.casefold)

    _ = apply_timing_filter(
        df,
        build_time_ok=build_time_ok,
        use_index_timing=use_index_timing,
        apply_filter=apply_now,
    )

    if apply_now and board_codes:
        board_member_ok = pd.Series(False, index=df.index)
        board_time_ok = pd.Series(False, index=df.index)
        for code in board_codes:
            members = get_board_members(code)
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

    buy_cond, sell_cond = conditions_block(df)
    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)
    return apply_guardrails(df, buy_cond, sell_cond, strategy_meta["sort_spec"])
