"""Typed candidate and slot transitions for rolling allocation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, cast

import numpy as np
import pandas as pd

from core.constants import COL_STOCK_CODE, COL_TRADE_DATE, DIRECTION_BUY, DIRECTION_SELL, SIGNAL_COL_DIRECTION

from .state import (
    AllocationDiagnostics,
    AllocationInputs,
    AllocationState,
    _finalize_slot_for_day,
    _prepare_day_slots_for_assignment,
)


def _select_next_candidate_signal(
    *,
    signals: tuple[tuple[str, str], ...],
    sig_idx: int,
    deferred_signals: list[tuple[str, str]],
    deferred_idx: int,
    use_group_cap: bool,
    group_cap_fallback: str,
    check_group,
    group_assign_count: dict[str, int],
) -> tuple[tuple[str, str] | None, bool, int, int, int, int]:
    deferred_inc = 0
    strict_reject_inc = 0
    while True:
        if sig_idx < len(signals):
            code, group_key = signals[sig_idx]
            sig_idx += 1
            if check_group is not None:
                ok, _ = check_group(group_key=group_key, group_assign_count=group_assign_count)
                if not ok:
                    deferred_inc += 1
                    if group_cap_fallback == "relax":
                        deferred_signals.append((code, group_key))
                    else:
                        strict_reject_inc += 1
                    continue
            return ((code, group_key), False, sig_idx, deferred_idx, deferred_inc, strict_reject_inc)

        if use_group_cap and group_cap_fallback == "relax" and deferred_idx < len(deferred_signals):
            candidate = deferred_signals[deferred_idx]
            deferred_idx += 1
            return (candidate, True, sig_idx, deferred_idx, deferred_inc, strict_reject_inc)

        return (None, False, sig_idx, deferred_idx, deferred_inc, strict_reject_inc)


def _append_slot_placeholder(rows: list[dict], *, next_date: pd.Timestamp, stock_code: str | None = None) -> None:
    rows.append(
        {
            COL_TRADE_DATE: next_date,
            COL_STOCK_CODE: stock_code,
            "open": np.nan,
            "close": np.nan,
            "high": np.nan,
            "low": np.nan,
            SIGNAL_COL_DIRECTION: None,
            "volume": np.nan,
        }
    )


def _append_segment_rows(
    rows: list[dict],
    meta: dict[str, Any],
    start: int,
    end: int,
    *,
    force_buy_at_start: bool = False,
    defer_sell_to_end: bool = False,
) -> None:
    """Append cached price-meta positions ``start..end`` in their original order."""

    dates = meta["dates"]
    codes = meta["stock_codes"]
    opens = meta["open"]
    closes = meta["close"]
    highs = meta["high"]
    lows = meta["low"]
    directions = meta["dir"]
    volume_arr = meta["volume"]
    previous_closes = meta.get("pre_close")
    upper_limits, lower_limits = meta.get("up_limit"), meta.get("down_limit")
    stock_names = meta.get("stock_names")
    append_row = rows.append
    if volume_arr is None:
        for pos in range(start, end + 1):
            direction = directions[pos]
            if force_buy_at_start and pos == start:
                direction = DIRECTION_BUY
            if defer_sell_to_end and pos != end and direction == DIRECTION_SELL:
                direction = None
            if defer_sell_to_end and pos == end:
                direction = DIRECTION_SELL
            append_row(
                {
                    COL_TRADE_DATE: dates[pos],
                    COL_STOCK_CODE: codes[pos],
                    "open": opens[pos],
                    "close": closes[pos],
                    "high": highs[pos],
                    "low": lows[pos],
                    SIGNAL_COL_DIRECTION: direction,
                    "volume": np.nan,
                    "pre_close": previous_closes[pos] if previous_closes is not None else np.nan,
                    "up_limit": upper_limits[pos] if upper_limits is not None else np.nan,
                    "down_limit": lower_limits[pos] if lower_limits is not None else np.nan,
                    "stock_name": stock_names[pos] if stock_names is not None else "",
                }
            )
        return
    for pos in range(start, end + 1):
        direction = directions[pos]
        if force_buy_at_start and pos == start:
            direction = DIRECTION_BUY
        if defer_sell_to_end and pos != end and direction == DIRECTION_SELL:
            direction = None
        if defer_sell_to_end and pos == end:
            direction = DIRECTION_SELL
        append_row(
            {
                COL_TRADE_DATE: dates[pos],
                COL_STOCK_CODE: codes[pos],
                "open": opens[pos],
                "close": closes[pos],
                "high": highs[pos],
                "low": lows[pos],
                SIGNAL_COL_DIRECTION: direction,
                "volume": volume_arr[pos],
                "pre_close": previous_closes[pos] if previous_closes is not None else np.nan,
                "up_limit": upper_limits[pos] if upper_limits is not None else np.nan,
                "down_limit": lower_limits[pos] if lower_limits is not None else np.nan,
                "stock_name": stock_names[pos] if stock_names is not None else "",
            }
        )


def _write_assigned_segment(
    *,
    rows: list[dict],
    last_row: dict,
    meta: dict[str, Any],
    idx: int,
    seg_end: int,
    row_is_empty: bool,
    defer_sell_to_end: bool = False,
) -> None:
    if row_is_empty:
        last_row[COL_STOCK_CODE] = meta["stock_codes"][idx]
        last_row["open"] = meta["open"][idx]
        last_row["close"] = meta["close"][idx]
        last_row["high"] = meta["high"][idx]
        last_row["low"] = meta["low"][idx]
        last_row[SIGNAL_COL_DIRECTION] = DIRECTION_BUY
        volume_arr = meta["volume"]
        last_row["volume"] = volume_arr[idx] if volume_arr is not None else np.nan
        previous_closes = meta.get("pre_close")
        stock_names = meta.get("stock_names")
        last_row["pre_close"] = previous_closes[idx] if previous_closes is not None else np.nan
        for field in ("up_limit", "down_limit"):
            values = meta.get(field)
            last_row[field] = values[idx] if values is not None else np.nan
        last_row["stock_name"] = stock_names[idx] if stock_names is not None else ""
        if seg_end > idx:
            _append_segment_rows(rows, meta, idx + 1, seg_end, defer_sell_to_end=defer_sell_to_end)
        return
    _append_segment_rows(rows, meta, idx, seg_end, force_buy_at_start=True, defer_sell_to_end=defer_sell_to_end)


def apply_assigned_candidate(
    *,
    rows: list[dict],
    last_row: dict,
    meta: dict[str, Any],
    idx: int,
    seg_end: int,
    row_is_empty: bool,
    defer_sell_to_end: bool = False,
    group_key: str,
    relax_phase: bool,
    check_group,
    group_assign_count: dict[str, int],
) -> int:
    _write_assigned_segment(
        rows=rows,
        last_row=last_row,
        meta=meta,
        idx=idx,
        seg_end=seg_end,
        defer_sell_to_end=defer_sell_to_end,
        row_is_empty=row_is_empty,
    )
    if check_group is None:
        return 0
    group_assign_count[group_key] = group_assign_count.get(group_key, 0) + 1
    return int(relax_phase)


def resolve_assignable_price_meta(
    code: str, *, date_np: np.datetime64, buy_timing: str, allow_missing_stock_data: bool, get_price_meta
) -> tuple[dict[str, Any] | None, int | None, int | None, str | None]:
    try:
        meta = get_price_meta(code)
    except KeyError:
        if not allow_missing_stock_data:
            raise
        return None, None, None, "missing_price"
    last_allowed_idx = meta["window_last_idx"]
    if last_allowed_idx < 0:
        return None, None, None, "missing_price"

    dates_arr = meta["dates"]
    idx = int(np.searchsorted(dates_arr, date_np, side="left"))
    if idx >= len(dates_arr) or dates_arr[idx] != date_np:
        return None, None, None, "missing_price"

    if buy_timing == "next_open":
        if idx >= meta["last_idx"] or idx + 1 > last_allowed_idx:
            return None, None, None, "no_next_bar"
    elif idx > last_allowed_idx:
        return None, None, None, "missing_price"

    return meta, idx, last_allowed_idx, None


def resolve_assignable_segment(
    code: str,
    *,
    date_np: np.datetime64,
    buy_timing: str,
    sell_timing: str,
    allow_missing_stock_data: bool,
    cons_cfg,
    get_price_meta,
    check_meta,
    resolve_segment_end,
) -> tuple[dict[str, Any] | None, int | None, int | None, bool, bool, str | None, str | None]:
    meta, idx, last_allowed_idx, skip_reason = resolve_assignable_price_meta(
        code,
        date_np=date_np,
        buy_timing=buy_timing,
        allow_missing_stock_data=allow_missing_stock_data,
        get_price_meta=get_price_meta,
    )
    if skip_reason is not None:
        return None, None, None, False, False, skip_reason, None
    if meta is None or idx is None or last_allowed_idx is None:
        return None, None, None, False, False, "missing_price", None

    ok, reason = check_meta(meta=meta, idx=idx, cons_cfg=cons_cfg)
    if not ok:
        return None, None, None, False, False, reason, None

    seg_end, window_end_mark, defer_sell_to_end = resolve_segment_end(
        meta, idx=idx, last_allowed_idx=last_allowed_idx, sell_timing=sell_timing
    )
    if seg_end < idx:
        return None, None, None, False, False, "missing_price", None
    return meta, idx, seg_end, window_end_mark, defer_sell_to_end, None, reason


@dataclass(slots=True)
class AllocationTransitionOwner:
    """Own candidate consumption and all mutable slot/day transitions."""

    inputs: AllocationInputs
    state: AllocationState
    diagnostics: AllocationDiagnostics

    def _assign_next_candidate(
        self,
        *,
        slot_idx: int,
        rows: list[dict],
        last_row: dict,
        row_is_empty: bool,
        date_np: np.datetime64,
        signals: tuple[tuple[str, str], ...],
    ) -> bool:
        inputs = self.inputs
        state = self.state
        diagnostics = self.diagnostics
        while True:
            (candidate, relax_phase, state.sig_idx, state.deferred_idx, deferred_inc, strict_reject_inc) = (
                _select_next_candidate_signal(
                    signals=signals,
                    sig_idx=state.sig_idx,
                    deferred_signals=state.deferred_signals,
                    deferred_idx=state.deferred_idx,
                    use_group_cap=inputs.use_group_cap,
                    group_cap_fallback=inputs.group_cap_fallback,
                    check_group=state.check_group,
                    group_assign_count=state.group_assign_count,
                )
            )
            diagnostics.group_cap_deferred += deferred_inc
            diagnostics.group_cap_strict_reject += strict_reject_inc
            if candidate is None:
                return False
            code, group_key = candidate
            (meta, idx, seg_end, _window_end_mark, _defer_sell_to_end, skip_reason, warn_reason) = (
                resolve_assignable_segment(
                    code,
                    date_np=date_np,
                    buy_timing=inputs.buy_timing,
                    sell_timing=inputs.sell_timing,
                    allow_missing_stock_data=inputs.allow_missing_stock_data,
                    cons_cfg=inputs.cons_cfg,
                    get_price_meta=state.get_price_meta,
                    check_meta=state.check_meta,
                    resolve_segment_end=state.resolve_segment_end,
                )
            )
            if skip_reason is not None:
                diagnostics.record_skip(skip_reason)
                continue
            if meta is None or idx is None or seg_end is None:
                diagnostics.skip_missing_price += 1
                continue
            if warn_reason == "missing_price":
                diagnostics.warn_missing_price += 1
            diagnostics.group_cap_relax_assign += apply_assigned_candidate(
                rows=rows,
                last_row=last_row,
                meta=meta,
                idx=idx,
                seg_end=seg_end,
                defer_sell_to_end=_defer_sell_to_end,
                row_is_empty=row_is_empty,
                group_key=group_key,
                relax_phase=relax_phase,
                check_group=state.check_group,
                group_assign_count=state.group_assign_count,
            )
            if _window_end_mark:
                state.reserved_owners[slot_idx] = code
            return True

    def _process_slot(
        self,
        *,
        slot_idx: int,
        date_np: np.datetime64,
        signals: tuple[tuple[str, str], ...],
        next_date: pd.Timestamp | None,
        eligible_open_slots: set[int] | None,
    ) -> None:
        inputs = self.inputs
        state = self.state
        rows = state.rows_list[slot_idx]
        last_row = rows[-1]
        stock_code = last_row[COL_STOCK_CODE]
        row_is_empty = stock_code is None or stock_code == ""
        allow_reentry = not row_is_empty and last_row[SIGNAL_COL_DIRECTION] == DIRECTION_SELL
        can_open_today = inputs.empty_reentry_mode == "fill_all" or (
            eligible_open_slots is not None and slot_idx in eligible_open_slots
        )
        assigned = False
        if slot_idx not in state.reserved_owners and can_open_today and (row_is_empty or allow_reentry):
            assigned = self._assign_next_candidate(
                slot_idx=slot_idx,
                rows=rows,
                last_row=last_row,
                row_is_empty=row_is_empty,
                date_np=date_np,
                signals=signals,
            )
        _finalize_slot_for_day(
            assigned=assigned,
            next_date=next_date,
            rows=rows,
            slot_idx=slot_idx,
            append_slot_placeholder=_append_slot_placeholder,
            rows_list=state.rows_list,
            trade_day_index=inputs.trade_day_index,
            avail_by_day_idx=state.avail_by_day_idx,
            held_stock_code=state.reserved_owners.get(slot_idx),
        )

    def process_trade_day(self, day_idx: int) -> None:
        inputs = self.inputs
        state = self.state
        date = inputs.trade_days[day_idx]
        signals = inputs.signals_by_date.get(date, ())
        state.reset_day_candidates()
        slots, next_date, eligible_open_slots = _prepare_day_slots_for_assignment(
            day_idx=day_idx,
            date=date,
            avail_by_day_idx=state.avail_by_day_idx,
            next_date_map=inputs.next_date_map,
            buy_timing=inputs.buy_timing,
            slot_assignment_mode=inputs.slot_assignment_mode,
            round_robin_cursor=state.round_robin_cursor,
            use_fill_all_reentry=inputs.empty_reentry_mode == "fill_all",
            reentry_controller=state.reentry_controller,
            signals_present=bool(signals),
            rows_list=state.rows_list,
        )
        date_np = cast(np.datetime64, inputs.trade_days_np[day_idx])
        for slot_idx in slots:
            self._process_slot(
                slot_idx=slot_idx,
                date_np=date_np,
                signals=signals,
                next_date=next_date,
                eligible_open_slots=eligible_open_slots,
            )
        if inputs.slot_assignment_mode == "round_robin" and signals and len(slots) > 1:
            state.round_robin_cursor = (state.round_robin_cursor + 1) % len(state.keys)


__all__ = [
    "AllocationTransitionOwner",
    "apply_assigned_candidate",
    "resolve_assignable_price_meta",
    "resolve_assignable_segment",
]
