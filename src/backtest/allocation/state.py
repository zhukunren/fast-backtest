"""Typed runtime state for rolling portfolio allocation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

import numpy as np
import pandas as pd

from backtest.panel_native import QuoteStore
from core.constants import COL_STOCK_CODE, COL_TRADE_DATE, SIGNAL_COL_DIRECTION
from core.exceptions import DataValidationError
from core.frames.normalizers import is_empty_value
from core.logging import log_info

from ..pipeline_result import AllocationBuildResult


def _build_slot_groups(num_j: int, num_i: int) -> tuple[int, ...]:
    groups: list[int] = []
    for j in range(1, num_j + 1):
        groups.extend([j] * num_i)
    return tuple(groups)


@dataclass(frozen=True, slots=True)
class FilteredSelectionRows:
    rows: np.ndarray
    terminal_dropped: int


def resolve_group_values(quote_store: QuoteStore, *, use_group_cap: bool, group_name: str) -> np.ndarray | None:
    if not use_group_cap:
        return None
    if group_name.casefold() in {"", "none", "code_prefix", "market"}:
        raise DataValidationError("portfolio.diversify_group_by 不再支持内置分组；必须是 QuoteStore 中的自定义列。")
    if group_name not in quote_store.columns:
        raise DataValidationError(f"portfolio.diversify_group_by={group_name!r} 不在 QuoteStore 中。")
    return quote_store.column(group_name)


def filter_selection_rows(
    raw_rows: np.ndarray,
    *,
    label: str,
    quote_store: QuoteStore,
    allowed_days: np.ndarray,
    last_day: np.datetime64,
    buy_timing: str,
) -> FilteredSelectionRows:
    rows = np.asarray(raw_rows, dtype=np.int64)
    if rows.ndim != 1:
        raise DataValidationError(f"{label} rows must be one-dimensional")
    if len(rows) and (rows.min() < 0 or rows.max() >= quote_store.index.row_count):
        raise DataValidationError(f"{label} rows contain an out-of-range position")
    dates = quote_store.index.trade_dates[rows]
    missing = np.unique(dates[~np.isin(dates, allowed_days)])
    if len(missing):
        sample = [pd.Timestamp(value).strftime("%Y-%m-%d") for value in missing[:5]]
        raise DataValidationError(f"{label} rows contain dates outside trade_days: {sample}")
    if buy_timing != "next_open":
        return FilteredSelectionRows(rows, 0)
    terminal = dates == last_day
    return FilteredSelectionRows(rows[~terminal], int(terminal.sum()))


@dataclass(slots=True)
class SelectionRecordState:
    quote_store: QuoteStore
    diversify_group_by: str
    group_values: np.ndarray | None
    records: dict[pd.Timestamp, list[tuple[str, str]]] = field(default_factory=dict)
    seen: set[tuple[np.datetime64, str]] = field(default_factory=set)

    def append_rows(self, rows: np.ndarray) -> None:
        for row in rows:
            self.append(int(row))

    def append(self, position: int) -> None:
        date_np = self.quote_store.index.trade_dates[position]
        code = str(self.quote_store.stock_code_by_row[position]).strip()
        identity = (date_np, code)
        if identity in self.seen:
            return
        self.seen.add(identity)
        group_key = self._group_key(position, code=code, date_np=date_np)
        date = pd.Timestamp(date_np).normalize()
        self.records.setdefault(date, []).append((code, group_key))

    def _group_key(self, position: int, *, code: str, date_np: np.datetime64) -> str:
        if self.group_values is None:
            return ""
        raw_group = self.group_values[position]
        group_key = "" if pd.isna(raw_group) else str(raw_group).strip()
        if not group_key:
            raise DataValidationError(
                f"portfolio.diversify_group_by={self.diversify_group_by!r} "
                f"contains an empty value for {code} on {pd.Timestamp(date_np).date()}"
            )
        return group_key

    def freeze(self) -> dict[pd.Timestamp, tuple[tuple[str, str], ...]]:
        return {date: tuple(values) for date, values in self.records.items()}


@dataclass(slots=True)
class SlotRows:
    """Append stock-day segments by column and materialize each slot once."""

    columns: dict[str, list[Any]]

    @classmethod
    def initialize(cls, dates: Sequence[pd.Timestamp], columns: Sequence[str]) -> SlotRows:
        initial: dict[str, list[Any]] = {column: [np.nan] * len(dates) for column in columns}
        initial[COL_TRADE_DATE] = list(dates)
        initial[COL_STOCK_CODE] = [None] * len(dates)
        initial[SIGNAL_COL_DIRECTION] = [None] * len(dates)
        return cls(initial)

    def last(self, name: str) -> Any:
        return self.columns[name][-1]

    def append_placeholder(self, date: pd.Timestamp, stock_code: str | None) -> None:
        values = {COL_TRADE_DATE: date, COL_STOCK_CODE: stock_code, SIGNAL_COL_DIRECTION: None}
        for name, column in self.columns.items():
            column.append(values.get(name, np.nan))

    def write_segment(self, segment: dict[str, list[Any]], *, replace_first: bool) -> None:
        for name, values in segment.items():
            column = self.columns[name]
            if not replace_first:
                column.extend(values)
            elif name == COL_TRADE_DATE:
                # An assigned empty slot keeps its official calendar label.
                column.extend(values[1:])
            else:
                column[-1:] = values

    def frame(self, columns: Sequence[str]) -> pd.DataFrame:
        return pd.DataFrame(self.columns, columns=list(columns))


@dataclass
class EmptyReentryController:
    mode: str
    num_j: int
    num_i: int
    _slot_groups: tuple[int, ...] = field(init=False, repr=False)
    _idle_ready: bool = field(default=False, init=False, repr=False)
    _ramp_start_day_idx: int | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        mode = str(self.mode or "").strip().lower() or "fill_all"
        self.mode = mode if mode in {"fill_all", "staggered"} else "fill_all"
        self._slot_groups = _build_slot_groups(int(self.num_j), int(self.num_i))

    def eligible_open_slots(
        self, *, day_idx: int, signals_present: bool, slots_to_process: Sequence[int], rows_list: Sequence[SlotRows]
    ) -> set[int]:
        slots = sorted(int(slot_idx) for slot_idx in slots_to_process)
        if not slots:
            return set()
        if self.mode == "fill_all":
            return set(slots)
        all_empty_available = self._all_slots_empty_available(slots, rows_list)
        if self._ramp_start_day_idx is None:
            if all_empty_available:
                self._idle_ready = True
            if self._idle_ready and signals_present:
                self._ramp_start_day_idx = day_idx
                self._idle_ready = False
                return {slot_idx for slot_idx in slots if self._slot_groups[slot_idx] <= 1}
            return set(slots)
        release_level = min(day_idx - self._ramp_start_day_idx + 1, self.num_j)
        eligible = {slot_idx for slot_idx in slots if self._slot_groups[slot_idx] <= release_level}
        if release_level >= self.num_j:
            self._ramp_start_day_idx = None
            self._idle_ready = all_empty_available and not signals_present
        return eligible

    def _all_slots_empty_available(self, slots: Sequence[int], rows_list: Sequence[SlotRows]) -> bool:
        if len(slots) != len(self._slot_groups):
            return False
        return all(is_empty_value(rows_list[slot_idx].last(COL_STOCK_CODE)) for slot_idx in slots)


def _order_slots_for_assignment(
    slots_to_process: list[int], *, slot_assignment_mode: str, round_robin_cursor: int
) -> list[int]:
    ordered_slots = sorted(slots_to_process)
    if slot_assignment_mode != "round_robin" or len(ordered_slots) <= 1:
        return ordered_slots
    rotate_by = round_robin_cursor % len(ordered_slots)
    if rotate_by == 0:
        return ordered_slots
    return ordered_slots[rotate_by:] + ordered_slots[:rotate_by]


def _schedule_slot_for_revisit(
    *,
    slot_idx: int,
    rows_list: list[SlotRows],
    trade_day_index: dict[np.datetime64, int],
    avail_by_day_idx: list[list[int]],
) -> None:
    revisit_date_np = np.datetime64(pd.Timestamp(rows_list[slot_idx].last(COL_TRADE_DATE)), "ns")
    revisit_idx = trade_day_index.get(revisit_date_np)
    if revisit_idx is not None:
        avail_by_day_idx[revisit_idx].append(slot_idx)


def _prime_slot_schedule(
    *, rows_list: list[SlotRows], trade_day_index: dict[np.datetime64, int], avail_by_day_idx: list[list[int]]
) -> None:
    for slot_idx in range(len(rows_list)):
        _schedule_slot_for_revisit(
            slot_idx=slot_idx, rows_list=rows_list, trade_day_index=trade_day_index, avail_by_day_idx=avail_by_day_idx
        )


def _prepare_day_slots_for_assignment(
    *,
    day_idx: int,
    date: pd.Timestamp,
    avail_by_day_idx: list[list[int]],
    next_date_map: dict[pd.Timestamp, pd.Timestamp],
    buy_timing: str,
    slot_assignment_mode: str,
    round_robin_cursor: int,
    use_fill_all_reentry: bool,
    reentry_controller: EmptyReentryController,
    signals_present: bool,
    rows_list: list[SlotRows],
) -> tuple[list[int], pd.Timestamp | None, set[int] | None]:
    slots_to_process = avail_by_day_idx[day_idx]
    if not slots_to_process:
        return [], None, None
    avail_by_day_idx[day_idx] = []
    next_date = next_date_map.get(date)
    if next_date is None and buy_timing != "signal_close":
        return [], next_date, None
    ordered_slots = _order_slots_for_assignment(
        slots_to_process, slot_assignment_mode=slot_assignment_mode, round_robin_cursor=round_robin_cursor
    )
    if use_fill_all_reentry:
        return ordered_slots, next_date, None
    eligible_open_slots = reentry_controller.eligible_open_slots(
        day_idx=day_idx, signals_present=signals_present, slots_to_process=ordered_slots, rows_list=rows_list
    )
    return ordered_slots, next_date, eligible_open_slots


def _finalize_slot_for_day(
    *,
    assigned: bool,
    next_date: pd.Timestamp | None,
    rows: SlotRows,
    slot_idx: int,
    rows_list: list[SlotRows],
    trade_day_index: dict[np.datetime64, int],
    avail_by_day_idx: list[list[int]],
    held_stock_code: str | None = None,
) -> None:
    if not assigned and next_date is not None:
        rows.append_placeholder(next_date, held_stock_code)
    if next_date is not None:
        _schedule_slot_for_revisit(
            slot_idx=slot_idx, rows_list=rows_list, trade_day_index=trade_day_index, avail_by_day_idx=avail_by_day_idx
        )


def build_trade_day_runtime(
    *, trade_days: list[pd.Timestamp], full_window_end_ts: pd.Timestamp
) -> tuple[dict[pd.Timestamp, pd.Timestamp], np.ndarray, dict[np.datetime64, int], np.datetime64, list[list[int]]]:
    next_date_map = {trade_days[index]: trade_days[index + 1] for index in range(len(trade_days) - 1)}
    trade_days_np = np.array(trade_days, dtype="datetime64[ns]")
    trade_day_index = {trade_days_np[index]: index for index in range(len(trade_days_np))}
    full_window_end_np = np.datetime64(pd.Timestamp(full_window_end_ts).normalize(), "ns")
    avail_by_day_idx: list[list[int]] = [[] for _ in trade_days_np]
    return (next_date_map, trade_days_np, trade_day_index, full_window_end_np, avail_by_day_idx)


@dataclass(frozen=True, slots=True)
class AllocationInputs:
    cfg: Any
    selection: Any
    quote_store: Any
    input_signal_rows: int
    prepared_signal_rows: int
    signals_by_date: dict[pd.Timestamp, tuple[tuple[str, str], ...]]
    trade_days: list[pd.Timestamp]
    next_date_map: dict[pd.Timestamp, pd.Timestamp]
    trade_days_np: np.ndarray
    trade_day_index: dict[np.datetime64, int]
    full_window_end_np: np.datetime64
    buy_timing: str
    sell_timing: str
    shift_t1_sell: bool
    allow_intraday: bool
    allow_missing_stock_data: bool
    empty_reentry_mode: str
    slot_assignment_mode: str
    diversify_group_by: str
    max_per_group_per_day: int
    group_cap_fallback: str
    use_group_cap: bool
    num_j: int
    num_i: int
    cons_cfg: Any
    out_cols: tuple[str, ...]


@dataclass(slots=True)
class AllocationState:
    dfs_rows: dict[str, SlotRows]
    keys: list[str]
    rows_list: list[SlotRows]
    avail_by_day_idx: list[list[int]]
    reentry_controller: EmptyReentryController
    price_meta_cache: dict[str, dict[str, Any]]
    get_price_meta: Callable[..., Any]
    resolve_segment_end: Callable[..., Any]
    check_meta: Callable[..., Any]
    check_group: Callable[..., Any] | None
    round_robin_cursor: int = 0
    sig_idx: int = 0
    deferred_signals: list[tuple[str, str]] = field(default_factory=list)
    deferred_idx: int = 0
    group_assign_count: dict[str, int] = field(default_factory=dict)
    # A segment without an executable exit owns its slot through the window.
    reserved_owners: dict[int, str] = field(default_factory=dict)

    def reset_day_candidates(self) -> None:
        self.sig_idx = 0
        self.deferred_signals.clear()
        self.deferred_idx = 0
        self.group_assign_count.clear()


@dataclass(slots=True)
class AllocationDiagnostics:
    input_signal_rows: int
    prepared_signal_rows: int
    trade_day_count: int
    slot_count: int
    buy_timing: str
    sell_timing: str
    skip_missing_price: int = 0
    skip_no_next_bar: int = 0
    skip_no_trade: int = 0
    skip_limit: int = 0
    skip_execution_ineligible: int = 0
    warn_missing_price: int = 0
    group_cap_deferred: int = 0
    group_cap_strict_reject: int = 0
    group_cap_relax_assign: int = 0

    def record_skip(self, reason: str) -> None:
        if reason == "no_next_bar":
            self.skip_no_next_bar += 1
        elif reason == "no_trade_day":
            self.skip_no_trade += 1
        elif reason == "limit_locked":
            self.skip_limit += 1
        elif reason == "execution_ineligible":
            self.skip_execution_ineligible += 1
        else:
            self.skip_missing_price += 1

    def to_dict(self) -> dict[str, object]:
        return {
            "input_signal_rows": self.input_signal_rows,
            "prepared_signal_rows": self.prepared_signal_rows,
            "trade_day_count": self.trade_day_count,
            "slot_count": self.slot_count,
            "buy_timing": self.buy_timing,
            "sell_timing": self.sell_timing,
            "skip_missing_price": self.skip_missing_price,
            "skip_no_next_bar": self.skip_no_next_bar,
            "skip_no_trade": self.skip_no_trade,
            "skip_limit": self.skip_limit,
            "skip_execution_ineligible": self.skip_execution_ineligible,
            "warn_missing_price": self.warn_missing_price,
            "group_cap_deferred": self.group_cap_deferred,
            "group_cap_strict_reject": self.group_cap_strict_reject,
            "group_cap_relax_assign": self.group_cap_relax_assign,
        }


@dataclass(frozen=True, slots=True)
class AllocationResultProjector:
    """Project final allocation frames and diagnostics from typed runtime state."""

    inputs: AllocationInputs
    state: AllocationState
    diagnostics: AllocationDiagnostics

    def build(self) -> AllocationBuildResult:
        out = {name: rows.frame(self.inputs.out_cols) for name, rows in self.state.dfs_rows.items()}
        self._log_constraint_summary()
        if self.inputs.use_group_cap:
            self._log_group_cap_summary()
        return AllocationBuildResult(trading_dfs=out, diagnostics=self.diagnostics.to_dict())

    def _log_constraint_summary(self) -> None:
        diagnostics = self.diagnostics
        skipped_total = (
            diagnostics.skip_missing_price
            + diagnostics.skip_no_next_bar
            + diagnostics.skip_no_trade
            + diagnostics.skip_limit
            + diagnostics.skip_execution_ineligible
        )
        if skipped_total <= 0 and diagnostics.warn_missing_price <= 0:
            return
        parts: list[str] = []
        if diagnostics.skip_missing_price:
            parts.append(f"缺行情/异常过滤 {diagnostics.skip_missing_price}")
        if diagnostics.skip_no_next_bar:
            parts.append(f"无next_bar {diagnostics.skip_no_next_bar}")
        if diagnostics.skip_no_trade:
            parts.append(f"停牌/无量 {diagnostics.skip_no_trade}")
        if diagnostics.skip_limit:
            parts.append(f"涨跌停 {diagnostics.skip_limit}")
        if diagnostics.skip_execution_ineligible:
            parts.append(f"成交日无买入资格 {diagnostics.skip_execution_ineligible}")
        if diagnostics.warn_missing_price:
            parts.append(f"缺行情/异常放行 {diagnostics.warn_missing_price}")
        log_info("滚动分配约束结果：" + "，".join(parts) + "。")

    def _log_group_cap_summary(self) -> None:
        inputs = self.inputs
        diagnostics = self.diagnostics
        parts = [
            f"group_by={inputs.diversify_group_by}",
            f"max_per_group_per_day={inputs.max_per_group_per_day}",
            f"fallback={inputs.group_cap_fallback}",
        ]
        if diagnostics.group_cap_deferred:
            parts.append(f"分组限额递延 {diagnostics.group_cap_deferred}")
        if diagnostics.group_cap_strict_reject:
            parts.append(f"严格拒绝 {diagnostics.group_cap_strict_reject}")
        if diagnostics.group_cap_relax_assign:
            parts.append(f"放宽回补 {diagnostics.group_cap_relax_assign}")
        log_info("滚动分散约束结果：" + "，".join(parts) + "。")


__all__ = [
    "AllocationDiagnostics",
    "AllocationInputs",
    "AllocationResultProjector",
    "AllocationState",
    "EmptyReentryController",
    "FilteredSelectionRows",
    "SelectionRecordState",
    "_finalize_slot_for_day",
    "_prepare_day_slots_for_assignment",
    "_prime_slot_schedule",
    "build_trade_day_runtime",
    "filter_selection_rows",
    "resolve_group_values",
]
