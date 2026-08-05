"""
Panel-signal assembly helpers for batch backtests.
"""
from __future__ import annotations

import time

import numpy as np
import pandas as pd

from core.caching.price_frame import mark_price_frame_normalized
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
from core.dataframe_schema import normalize_signal_frame
from core.exceptions import ConfigurationError
from core.invariants import ensure_trade_date_normalized
from core.schema import SIGNAL_NORMALIZED_ATTR
from backtest.raw_signal_events import filter_raw_signal_events

from .engine_batch_support import _normalized_nonempty_stock_codes
from .pipeline_result import BatchBacktestResult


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


def _buy_event_mask(frame: pd.DataFrame) -> pd.Series:
    if SIGNAL_COL_BUY in frame.columns:
        return frame[SIGNAL_COL_BUY].fillna(False).astype(bool)
    return frame[SIGNAL_COL_DIRECTION].eq(DIRECTION_BUY)


def _sell_event_mask(frame: pd.DataFrame) -> pd.Series:
    if SIGNAL_COL_SELL in frame.columns:
        return frame[SIGNAL_COL_SELL].fillna(False).astype(bool)
    return frame[SIGNAL_COL_DIRECTION].eq(DIRECTION_SELL)


def _price_frame_with_panel_directions(
    price_df: pd.DataFrame,
    signal_frame: pd.DataFrame,
) -> pd.DataFrame:
    if price_df is None or price_df.empty:
        return pd.DataFrame()
    price_cols = [
        col
        for col in (
            COL_TRADE_DATE,
            COL_STOCK_CODE,
            "open",
            "close",
            "high",
            "low",
            SIGNAL_COL_DIRECTION,
            SIGNAL_COL_BUY,
            SIGNAL_COL_SELL,
            "volume",
            "stock_name",
        )
        if col in price_df.columns
    ]
    out = price_df.loc[:, price_cols].copy()
    if out.empty:
        return out
    if not pd.api.types.is_datetime64_any_dtype(out[COL_TRADE_DATE]):
        out = ensure_trade_date_normalized(out, col=COL_TRADE_DATE)
    if not out[COL_TRADE_DATE].is_monotonic_increasing:
        out = out.sort_values(COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)
    if SIGNAL_COL_DIRECTION not in out.columns:
        out[SIGNAL_COL_DIRECTION] = ""
    else:
        out[SIGNAL_COL_DIRECTION] = ""
    out[SIGNAL_COL_BUY] = False
    out[SIGNAL_COL_SELL] = False
    if signal_frame is None or signal_frame.empty or SIGNAL_COL_DIRECTION not in signal_frame.columns:
        return mark_price_frame_normalized(out)

    event_dates = signal_frame[COL_TRADE_DATE]
    if not pd.api.types.is_datetime64_any_dtype(event_dates):
        event_dates = ensure_trade_date_normalized(
            signal_frame.loc[:, [COL_TRADE_DATE]].copy(),
            col=COL_TRADE_DATE,
        )[COL_TRADE_DATE]
    if SIGNAL_COL_BUY in signal_frame.columns:
        buy_events_all = signal_frame[SIGNAL_COL_BUY].fillna(False).to_numpy(dtype=bool, copy=False)
    else:
        buy_events_all = (
            signal_frame[SIGNAL_COL_DIRECTION]
            .astype(str)
            .str.strip()
            .str.lower()
            .eq(DIRECTION_BUY)
            .to_numpy(dtype=bool, copy=False)
        )
    if SIGNAL_COL_SELL in signal_frame.columns:
        sell_events_all = signal_frame[SIGNAL_COL_SELL].fillna(False).to_numpy(dtype=bool, copy=False)
    else:
        sell_events_all = (
            signal_frame[SIGNAL_COL_DIRECTION]
            .astype(str)
            .str.strip()
            .str.lower()
            .eq(DIRECTION_SELL)
            .to_numpy(dtype=bool, copy=False)
        )
    event_mask = buy_events_all | sell_events_all
    if not bool(event_mask.any()):
        return mark_price_frame_normalized(out)

    price_dates_np = out[COL_TRADE_DATE].to_numpy(dtype="datetime64[ns]", copy=False)
    event_dates_np = event_dates.to_numpy(dtype="datetime64[ns]", copy=False)[event_mask]
    buy_events = buy_events_all[event_mask]
    sell_events = sell_events_all[event_mask]
    positions = np.searchsorted(price_dates_np, event_dates_np, side="left")
    in_bounds = positions < len(price_dates_np)
    valid = np.zeros(len(positions), dtype=bool)
    if bool(in_bounds.any()):
        valid[in_bounds] = price_dates_np[positions[in_bounds]] == event_dates_np[in_bounds]
    if bool(valid.any()):
        buy_arr = out[SIGNAL_COL_BUY].to_numpy(dtype=bool, copy=True)
        sell_arr = out[SIGNAL_COL_SELL].to_numpy(dtype=bool, copy=True)
        direction_arr = out[SIGNAL_COL_DIRECTION].to_numpy(dtype=object, copy=True)
        valid_pos = positions[valid]
        valid_buy = buy_events[valid]
        valid_sell = sell_events[valid]
        buy_arr[valid_pos] = valid_buy
        sell_arr[valid_pos] = valid_sell
        direction_arr[valid_pos] = np.where(valid_sell, DIRECTION_SELL, np.where(valid_buy, DIRECTION_BUY, ""))
        out[SIGNAL_COL_BUY] = buy_arr
        out[SIGNAL_COL_SELL] = sell_arr
        out[SIGNAL_COL_DIRECTION] = direction_arr
    return mark_price_frame_normalized(out)


def _lazy_price_frames_from_panel(
    price_panel: pd.DataFrame | None,
    stock_codes: set[str],
    *,
    first_buy_dates: pd.Series | dict[str, pd.Timestamp] | None = None,
) -> dict[str, pd.DataFrame]:
    if price_panel is None or price_panel.empty or not stock_codes:
        return {}
    if COL_STOCK_CODE not in price_panel.columns or COL_TRADE_DATE not in price_panel.columns:
        return {}

    normalized_codes = set(_normalized_nonempty_stock_codes(stock_codes))
    if not normalized_codes:
        return {}

    code_series = price_panel[COL_STOCK_CODE].astype(str).str.strip().str.upper()
    mask = code_series.isin(normalized_codes).to_numpy(dtype=bool, copy=False)
    if not bool(mask.any()):
        return {}

    price_cols = [
        col
        for col in (
            COL_TRADE_DATE,
            COL_STOCK_CODE,
            "open",
            "close",
            "high",
            "low",
            "volume",
            "stock_name",
        )
        if col in price_panel.columns
    ]
    subset = price_panel.loc[mask, price_cols].copy()
    subset[COL_STOCK_CODE] = subset[COL_STOCK_CODE].astype(str).str.strip().str.upper()
    if not pd.api.types.is_datetime64_any_dtype(subset[COL_TRADE_DATE]):
        subset = ensure_trade_date_normalized(subset, col=COL_TRADE_DATE)
    subset = subset.sort_values([COL_STOCK_CODE, COL_TRADE_DATE], kind="mergesort").reset_index(drop=True)
    if first_buy_dates is not None:
        first_dates = pd.Series(first_buy_dates)
        if not first_dates.empty:
            first_dates.index = first_dates.index.astype(str).str.strip().str.upper()
            first_dates = pd.to_datetime(first_dates, errors="coerce").dt.normalize()
            first_for_row = subset[COL_STOCK_CODE].map(first_dates)
            has_first = first_for_row.notna()
            at_or_after_first = (subset[COL_TRADE_DATE] >= first_for_row) & has_first
            keep_arr = at_or_after_first.to_numpy(dtype=bool, copy=False)
            previous_arr = np.zeros(len(subset), dtype=bool)
            if len(subset) > 1:
                codes_np = subset[COL_STOCK_CODE].to_numpy(copy=False)
                previous_arr[:-1] = keep_arr[1:] & (codes_np[:-1] == codes_np[1:])
            keep_mask = (~has_first).to_numpy(dtype=bool, copy=False) | keep_arr | previous_arr
            subset = subset.loc[keep_mask].reset_index(drop=True)
    return {
        str(code).strip().upper(): group.reset_index(drop=True)
        for code, group in subset.groupby(COL_STOCK_CODE, sort=False)
    }


def _apply_panel_raw_signals(
    signal_panel: pd.DataFrame,
    *,
    spec=None,
    execution_policy,
    resolved_window,
    cfg,
) -> tuple[pd.DataFrame, dict[str, int]]:
    if not {SIGNAL_COL_BUY_RAW, SIGNAL_COL_SELL_RAW}.issubset(signal_panel.columns):
        return signal_panel, {"shift": 0, "shift_fail": 0}

    work = signal_panel
    start_eval = resolved_window[2] if resolved_window is not None else None
    end_eval = resolved_window[3] if resolved_window is not None else None
    raw_events = filter_raw_signal_events(
        work,
        spec=spec,
        execution_policy=execution_policy,
        start_eval=start_eval,
        end_eval=end_eval,
        error_cls=ConfigurationError,
    )
    candidate_buy = raw_events.buy
    if not bool(candidate_buy.any()):
        return work.iloc[0:0].copy(), {"shift": 0, "shift_fail": 0}

    candidate_codes = set(work.loc[candidate_buy, COL_STOCK_CODE].dropna().unique().tolist())
    if not candidate_codes:
        return work.iloc[0:0].copy(), {"shift": 0, "shift_fail": 0}

    code_mask = work[COL_STOCK_CODE].isin(candidate_codes).to_numpy(dtype=bool, copy=False)
    event_mask = code_mask & (raw_events.buy | raw_events.sell)
    if raw_events.inside_window is not None:
        event_mask &= raw_events.inside_window
    if not bool(event_mask.any()):
        return work.iloc[0:0].copy(), {"shift": 0, "shift_fail": 0}

    out = work.loc[event_mask].copy()
    buy_events = raw_events.buy[event_mask]
    sell_events = raw_events.sell[event_mask]
    out[SIGNAL_COL_BUY_RAW] = buy_events
    out[SIGNAL_COL_SELL_RAW] = sell_events
    out[SIGNAL_COL_BUY] = buy_events
    out[SIGNAL_COL_SELL] = sell_events
    directions = np.full(len(out), "", dtype=object)
    directions[buy_events] = DIRECTION_BUY
    directions[sell_events] = DIRECTION_SELL
    out[SIGNAL_COL_DIRECTION] = directions
    return (
        out.sort_values([COL_STOCK_CODE, COL_TRADE_DATE], kind="mergesort").reset_index(drop=True),
        {"shift": 0, "shift_fail": 0},
    )


def _normalize_panel_signal_contract(signal_panel: pd.DataFrame) -> pd.DataFrame:
    required = {COL_TRADE_DATE, COL_STOCK_CODE}
    missing = sorted(required - set(signal_panel.columns), key=str.casefold)
    if missing:
        raise ConfigurationError(f"build_panel_signals(panel) 返回值缺少列: {missing}")

    raw_columns = {SIGNAL_COL_BUY_RAW, SIGNAL_COL_SELL_RAW}
    present_raw = raw_columns & set(signal_panel.columns)
    if present_raw and present_raw != raw_columns:
        missing_raw = sorted(raw_columns - present_raw, key=str.casefold)
        raise ConfigurationError(
            f"build_panel_signals(panel) raw signal contract incomplete; missing: {missing_raw}"
        )
    has_raw_signals = present_raw == raw_columns
    has_direction = SIGNAL_COL_DIRECTION in signal_panel.columns
    if not has_raw_signals and not has_direction:
        raise ConfigurationError(
            "build_panel_signals(panel) must return direction or "
            "buy_signal_raw/sell_signal_raw"
        )

    work = signal_panel.copy()
    work[COL_STOCK_CODE] = work[COL_STOCK_CODE].astype(str).str.strip().str.upper()
    work = ensure_trade_date_normalized(work, col=COL_TRADE_DATE)
    if has_direction:
        work[SIGNAL_COL_DIRECTION] = work[SIGNAL_COL_DIRECTION].astype(str).str.strip().str.lower()
        invalid = set(work[SIGNAL_COL_DIRECTION].unique()) - {"", DIRECTION_BUY, DIRECTION_SELL}
        if invalid:
            raise ConfigurationError(
                f"build_panel_signals(panel) direction 存在非法值: {sorted(invalid)}"
            )
    return work


def build_panel_signal_batch_result(
    signal_panel: pd.DataFrame,
    *,
    price_frames_by_stock: dict[str, pd.DataFrame] | None,
    stock_code_list: list[str],
    stock_industry_map,
    price_panel: pd.DataFrame | None = None,
    compute_metrics: bool = False,
    execution_policy,
    resolved_window,
    spec=None,
    cfg,
    base_stage_timings: dict[str, float] | None = None,
    trade_state_runtime=None,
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
    work = _normalize_panel_signal_contract(signal_panel)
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
        spec=spec,
        execution_policy=execution_policy,
        resolved_window=resolved_window,
        cfg=cfg,
    )
    timings["batch_panel_apply_raw_signals"] = time.perf_counter() - apply_start
    buy_mask = _buy_event_mask(work).to_numpy(dtype=bool, copy=False)
    if not bool(buy_mask.any()):
        timings["batch_panel_signal_total"] = time.perf_counter() - total_start
        return BatchBacktestResult(
            summaries=[],
            summary_df=None,
            signal_frames=None,
            price_frames=None,
            stage_timings_sec=timings or None,
        )

    signal_codes = set(_normalized_nonempty_stock_codes(work.loc[buy_mask, COL_STOCK_CODE].unique()))
    first_buy_dates = (
        work.loc[buy_mask, [COL_STOCK_CODE, COL_TRADE_DATE]]
        .groupby(COL_STOCK_CODE, sort=False)[COL_TRADE_DATE]
        .min()
    )
    lazy_start = time.perf_counter()
    price_frames_lookup = dict(price_frames_by_stock or {})
    missing_signal_codes = signal_codes - set(_normalized_nonempty_stock_codes(price_frames_lookup.keys()))
    if missing_signal_codes and price_panel is not None:
        price_frames_lookup.update(
            _lazy_price_frames_from_panel(
                price_panel,
                missing_signal_codes,
                first_buy_dates=first_buy_dates,
            )
        )
    if not price_frames_by_stock and price_panel is not None:
        timings["batch_panel_lazy_price_split"] = time.perf_counter() - lazy_start

    signal_frames: dict[str, pd.DataFrame] = {}
    price_frames: dict[str, pd.DataFrame] = {}
    summaries: list[dict[str, object]] = []
    split_start = time.perf_counter()
    for code, frame in work.groupby(COL_STOCK_CODE, sort=False):
        if code not in price_frames_lookup:
            continue
        frame = frame.reset_index(drop=True)
        frame_buy_mask = _buy_event_mask(frame)
        if not bool(frame_buy_mask.any()):
            continue
        buy_frame = frame.loc[frame_buy_mask].copy().reset_index(drop=True)
        buy_frame[SIGNAL_COL_DIRECTION] = DIRECTION_BUY
        buy_frame = _attach_panel_signal_industry(buy_frame, stock_industry_map=stock_industry_map)
        buy_frame.attrs.pop(SIGNAL_NORMALIZED_ATTR, None)
        buy_frame = normalize_signal_frame(buy_frame)
        signal_frames[code] = buy_frame
        price_df = _price_frame_with_panel_directions(price_frames_lookup[code], frame)
        price_frames[code] = price_df
        buy_cnt = int(frame_buy_mask.sum())
        sell_cnt = int(_sell_event_mask(frame).sum())
        if compute_metrics:
            from .metrics.engine_metrics import backtest_results

            summary, _trades_df, _equity_curve = backtest_results(
                price_df,
                initial_capital=1,
                stock_code=None,
                execution_policy=execution_policy,
                return_details=False,
                cfg=cfg,
                trade_state_runtime=trade_state_runtime,
            )
            summary["stock_code"] = code
            if not summary.get("代码"):
                summary["代码"] = code
            summary["买入信号数"] = buy_cnt
            summary["卖出信号数"] = sell_cnt
        else:
            summary = {
                "stock_code": code,
                "代码": code,
                "买入信号数": buy_cnt,
                "卖出信号数": sell_cnt,
            }
        summary["_t1_shift_cnt"] = int(t1_stats.get("shift", 0) or 0) if not summaries else 0
        summary["_t1_shift_fail_cnt"] = int(t1_stats.get("shift_fail", 0) or 0) if not summaries else 0
        summary["_t_read_sec"] = 0.0
        summary["_t_state_machine_sec"] = 0.0
        summaries.append(summary)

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
    if compute_metrics:
        if trade_state_runtime is not None:
            trade_state_runtime.reset_t1_stats()
        else:
            from backtest.trade_state_machine import reset_t1_stats

            reset_t1_stats()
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
