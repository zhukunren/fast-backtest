"""
Panel-signal assembly helpers for batch backtests.
"""
from __future__ import annotations

import time

import numpy as np
import pandas as pd

from core.constants import (
    COL_STOCK_CODE,
    COL_TRADE_DATE,
    DIRECTION_BUY,
    DIRECTION_SELL,
    SIGNAL_COL_BUY,
    SIGNAL_COL_BUY_RAW,
    SIGNAL_COL_DIRECTION,
    SIGNAL_COL_SELL,
    SIGNAL_COL_SELL_RAW,
)
from core.exceptions import ConfigurationError
from core.invariants import ensure_trade_date_normalized
from backtest.trade_state_machine import apply_trade_state_machine

from .engine_batch_support import _normalized_nonempty_stock_codes
from .execution_semantics import resolve_execution_semantics
from .results import BatchBacktestResult


def _attach_panel_signal_industry(
    signal_panel: pd.DataFrame,
    *,
    stock_industry_map,
) -> pd.DataFrame:
    if (
        signal_panel is None
        or signal_panel.empty
        or stock_industry_map is None
        or "industry" in signal_panel.columns
        or COL_STOCK_CODE not in signal_panel.columns
    ):
        return signal_panel
    out = signal_panel.copy()
    codes = out[COL_STOCK_CODE].astype(str).str.strip().str.upper()
    out["industry"] = codes.map(stock_industry_map)
    return out


def _price_frame_with_panel_directions(
    price_df: pd.DataFrame,
    signal_frame: pd.DataFrame,
) -> pd.DataFrame:
    price_cols = [
        col
        for col in (
            COL_TRADE_DATE,
            COL_STOCK_CODE,
            "stock_name",
            "open",
            "close",
            "high",
            "low",
            SIGNAL_COL_DIRECTION,
            "volume",
        )
        if col in price_df.columns
    ]
    out = price_df.loc[:, price_cols].copy()
    if out.empty:
        return out
    if SIGNAL_COL_DIRECTION not in out.columns:
        out[SIGNAL_COL_DIRECTION] = ""
    else:
        out[SIGNAL_COL_DIRECTION] = ""
    if signal_frame is None or signal_frame.empty or SIGNAL_COL_DIRECTION not in signal_frame.columns:
        return out

    price_dates = ensure_trade_date_normalized(out, col=COL_TRADE_DATE)[COL_TRADE_DATE]
    signal_work = signal_frame.loc[:, [COL_TRADE_DATE, SIGNAL_COL_DIRECTION]].copy()
    signal_work = ensure_trade_date_normalized(signal_work, col=COL_TRADE_DATE)
    signal_work[SIGNAL_COL_DIRECTION] = signal_work[SIGNAL_COL_DIRECTION].astype(str).str.strip().str.lower()
    signal_work = signal_work.loc[signal_work[SIGNAL_COL_DIRECTION].isin({DIRECTION_BUY, DIRECTION_SELL})]
    if signal_work.empty:
        return out
    direction_map = signal_work.drop_duplicates(subset=[COL_TRADE_DATE], keep="last").set_index(COL_TRADE_DATE)[
        SIGNAL_COL_DIRECTION
    ]
    mapped = price_dates.map(direction_map)
    has_signal = mapped.notna()
    if bool(has_signal.any()):
        out.loc[has_signal, SIGNAL_COL_DIRECTION] = mapped.loc[has_signal].to_numpy(dtype=object, copy=False)
    return out


def _apply_panel_raw_signals(
    signal_panel: pd.DataFrame,
    *,
    execution_policy,
    resolved_window,
    cfg,
) -> tuple[pd.DataFrame, dict[str, int]]:
    if not {SIGNAL_COL_BUY_RAW, SIGNAL_COL_SELL_RAW}.issubset(signal_panel.columns):
        return signal_panel, {"shift": 0, "shift_fail": 0}

    work = signal_panel
    semantics = resolve_execution_semantics(execution_policy)
    start_eval = resolved_window[2] if resolved_window is not None else None
    end_eval = resolved_window[3] if resolved_window is not None else None
    candidate_buy = work[SIGNAL_COL_BUY_RAW].fillna(False).to_numpy(dtype=bool, copy=True)
    if start_eval is not None and end_eval is not None:
        candidate_inside = ((work[COL_TRADE_DATE] >= start_eval) & (work[COL_TRADE_DATE] <= end_eval)).to_numpy(
            dtype=bool,
            copy=False,
        )
        candidate_buy &= candidate_inside
        if not semantics.allow_terminal_buy:
            candidate_buy &= (~work[COL_TRADE_DATE].eq(end_eval).to_numpy(dtype=bool, copy=False))
    if not bool(candidate_buy.any()):
        return work.iloc[0:0].copy(), {"shift": 0, "shift_fail": 0}

    candidate_codes = set(work.loc[candidate_buy, COL_STOCK_CODE].dropna().unique().tolist())
    if not candidate_codes:
        return work.iloc[0:0].copy(), {"shift": 0, "shift_fail": 0}

    work = (
        work.loc[work[COL_STOCK_CODE].isin(candidate_codes)]
        .sort_values([COL_STOCK_CODE, COL_TRADE_DATE], kind="mergesort")
        .reset_index(drop=True)
    )

    out_frames: list[pd.DataFrame] = []
    total_shift = 0
    total_shift_fail = 0
    for _code, group in work.groupby(COL_STOCK_CODE, sort=False):
        buy_raw = group[SIGNAL_COL_BUY_RAW].fillna(False).to_numpy(dtype=bool)
        sell_raw = group[SIGNAL_COL_SELL_RAW].fillna(False).to_numpy(dtype=bool)
        if getattr(group, "empty", True):
            continue
        inside = None
        if start_eval is not None and end_eval is not None:
            inside = (
                (group[COL_TRADE_DATE] >= start_eval)
                & (group[COL_TRADE_DATE] <= end_eval)
            ).to_numpy(dtype=bool)
            buy_raw = buy_raw & inside
            sell_raw = sell_raw & inside
            if not semantics.allow_terminal_buy:
                end_mask = group[COL_TRADE_DATE].eq(end_eval).to_numpy(dtype=bool)
                buy_raw = buy_raw & (~end_mask)
        if not bool(buy_raw.any()):
            continue
        buy_trade, sell_trade = apply_trade_state_machine(
            buy_raw,
            sell_raw,
            trade_dates=None,
            stock_code=str(group[COL_STOCK_CODE].iloc[0]),
            print_on_shift=False,
            shift_t1_sell=semantics.shift_t1_sell,
            allow_terminal_buy=semantics.allow_terminal_buy,
            aggregate_t1_stats=True,
            cfg=cfg,
        )
        if not bool(buy_trade.any()):
            continue
        event_mask = buy_trade | sell_trade
        if inside is not None:
            event_mask = event_mask & inside
        if not bool(event_mask.any()):
            continue
        group = group.loc[event_mask].copy()
        group[SIGNAL_COL_BUY_RAW] = buy_raw[event_mask]
        group[SIGNAL_COL_SELL_RAW] = sell_raw[event_mask]
        group[SIGNAL_COL_BUY] = buy_trade[event_mask]
        group[SIGNAL_COL_SELL] = sell_trade[event_mask]
        filtered_buy_trade = buy_trade[event_mask]
        filtered_sell_trade = sell_trade[event_mask]
        directions = np.full(len(group), "", dtype=object)
        directions[filtered_buy_trade] = DIRECTION_BUY
        directions[filtered_sell_trade] = DIRECTION_SELL
        group[SIGNAL_COL_DIRECTION] = directions
        out_frames.append(group)

    try:
        from backtest.trade_state_machine import get_t1_stats

        stats = get_t1_stats()
        total_shift = int(stats.get("shift", 0) or 0)
        total_shift_fail = int(stats.get("shift_fail", 0) or 0)
    except Exception:
        total_shift = 0
        total_shift_fail = 0

    if not out_frames:
        return work.iloc[0:0].copy(), {"shift": total_shift, "shift_fail": total_shift_fail}
    return (
        pd.concat(out_frames, ignore_index=True)
        .sort_values([COL_STOCK_CODE, COL_TRADE_DATE], kind="mergesort")
        .reset_index(drop=True),
        {"shift": total_shift, "shift_fail": total_shift_fail},
    )


def build_panel_signal_batch_result(
    signal_panel: pd.DataFrame,
    *,
    price_frames_by_stock: dict[str, pd.DataFrame],
    stock_code_list: list[str],
    stock_industry_map,
    execution_policy,
    resolved_window,
    cfg,
    base_stage_timings: dict[str, float] | None = None,
) -> BatchBacktestResult:
    timings = dict(base_stage_timings or {})
    total_start = time.perf_counter()
    if signal_panel is None or signal_panel.empty:
        timings["batch_panel_signal_total"] = time.perf_counter() - total_start
        return BatchBacktestResult(
            summaries=[],
            summary_df=None,
            signal_frames=None,
            price_frames=None,
            stage_timings_sec=timings or None,
        )
    required = {COL_TRADE_DATE, COL_STOCK_CODE, SIGNAL_COL_DIRECTION}
    missing = sorted(required - set(signal_panel.columns), key=str.casefold)
    if missing:
        raise ConfigurationError(f"build_panel_signals(panel) 返回值缺少列: {missing}")

    work = signal_panel.copy()
    work[COL_STOCK_CODE] = work[COL_STOCK_CODE].astype(str).str.strip().str.upper()
    work = ensure_trade_date_normalized(work, col=COL_TRADE_DATE)
    work[SIGNAL_COL_DIRECTION] = work[SIGNAL_COL_DIRECTION].astype(str).str.strip().str.lower()
    invalid = set(work[SIGNAL_COL_DIRECTION].unique()) - {"", DIRECTION_BUY, DIRECTION_SELL}
    if invalid:
        raise ConfigurationError(f"build_panel_signals(panel) direction 存在非法值: {sorted(invalid)}")
    if work.duplicated(subset=[COL_TRADE_DATE, COL_STOCK_CODE], keep=False).any():
        sample = work.loc[
            work.duplicated(subset=[COL_TRADE_DATE, COL_STOCK_CODE], keep=False),
            [COL_TRADE_DATE, COL_STOCK_CODE],
        ].head(5)
        raise ConfigurationError(
            "build_panel_signals(panel) 返回值存在重复 trade_date+stock_code: "
            f"{sample.to_dict(orient='records')}"
        )

    allowed_codes = set(_normalized_nonempty_stock_codes(stock_code_list))
    if allowed_codes:
        work = work.loc[work[COL_STOCK_CODE].isin(allowed_codes)].copy()
    apply_start = time.perf_counter()
    work, t1_stats = _apply_panel_raw_signals(
        work,
        execution_policy=execution_policy,
        resolved_window=resolved_window,
        cfg=cfg,
    )
    timings["batch_panel_apply_raw_signals"] = time.perf_counter() - apply_start
    buy_mask = work[SIGNAL_COL_DIRECTION].eq(DIRECTION_BUY)
    if not bool(buy_mask.any()):
        timings["batch_panel_signal_total"] = time.perf_counter() - total_start
        return BatchBacktestResult(
            summaries=[],
            summary_df=None,
            signal_frames=None,
            price_frames=None,
            stage_timings_sec=timings or None,
        )

    work = work.sort_values([COL_STOCK_CODE, COL_TRADE_DATE], kind="mergesort").reset_index(drop=True)
    signal_frames: dict[str, pd.DataFrame] = {}
    price_frames: dict[str, pd.DataFrame] = {}
    summaries: list[dict[str, object]] = []
    split_start = time.perf_counter()
    for code, frame in work.groupby(COL_STOCK_CODE, sort=False):
        if code not in price_frames_by_stock:
            continue
        frame = frame.reset_index(drop=True)
        frame_buy_mask = frame[SIGNAL_COL_DIRECTION].eq(DIRECTION_BUY)
        if not bool(frame_buy_mask.any()):
            continue
        buy_frame = frame.loc[frame_buy_mask].reset_index(drop=True)
        buy_frame = _attach_panel_signal_industry(buy_frame, stock_industry_map=stock_industry_map)
        signal_frames[code] = buy_frame
        price_frames[code] = _price_frame_with_panel_directions(price_frames_by_stock[code], frame)
        buy_cnt = int(frame_buy_mask.sum())
        sell_cnt = int(frame[SIGNAL_COL_DIRECTION].eq(DIRECTION_SELL).sum())
        summaries.append(
            {
                "stock_code": code,
                "代码": code,
                "买入信号数": buy_cnt,
                "卖出信号数": sell_cnt,
                "_t1_shift_cnt": int(t1_stats.get("shift", 0) or 0) if not summaries else 0,
                "_t1_shift_fail_cnt": int(t1_stats.get("shift_fail", 0) or 0) if not summaries else 0,
                "_t_read_sec": 0.0,
                "_t_trade_func_sec": 0.0,
                "_t_state_machine_sec": 0.0,
            }
        )

    if not signal_frames:
        timings["batch_panel_signal_split"] = time.perf_counter() - split_start
        timings["batch_panel_signal_total"] = time.perf_counter() - total_start
        return BatchBacktestResult(
            summaries=[],
            summary_df=None,
            signal_frames=None,
            price_frames=None,
            stage_timings_sec=timings or None,
        )
    timings["batch_panel_signal_split"] = time.perf_counter() - split_start
    timings["batch_panel_signal_total"] = time.perf_counter() - total_start
    return BatchBacktestResult(
        summaries=summaries,
        summary_df=pd.DataFrame(summaries),
        signal_frames=signal_frames,
        price_frames=price_frames,
        stage_timings_sec=timings or None,
    )


__all__ = [
    "build_panel_signal_batch_result",
]
