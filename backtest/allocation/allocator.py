"""
Rolling portfolio allocation from TopN daily signals.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from functools import partial
from typing import Any, Dict, Literal, Optional

import numpy as np
import pandas as pd

from backtest.panel_native import QuoteStore, SelectionBatch
from core.constants import COL_STOCK_CODE, COL_TRADE_DATE, COL_UNIVERSE_ELIGIBLE, DIRECTION_SELL, SIGNAL_COL_DIRECTION
from core.exceptions import DataValidationError
from core.logging import log_info, log_warn

from ..constraints import DiversifyConstraint, HardRuleConstraint, check_execution_quote_at
from ..pipeline_result import AllocationBuildResult
from ..trade_calendar import normalize_trade_days_index
from .state import (
    AllocationDiagnostics,
    AllocationInputs,
    AllocationResultProjector,
    AllocationState,
    EmptyReentryController,
    SelectionRecordState,
    SlotRows,
    _prime_slot_schedule,
    build_trade_day_runtime,
    filter_selection_rows,
    resolve_group_values,
)
from .transition import AllocationTransitionOwner


class _NullProgressBar:
    def __enter__(self) -> _NullProgressBar:
        return self

    def __exit__(self, exc_type, exc, tb) -> Literal[False]:
        return False

    def update(self, _n: int = 1) -> None:
        return None


def _should_show_progress(*, cfg, total: int) -> bool:
    if bool(cfg.run.quiet):
        return False
    if total <= 256:
        return False
    return bool(sys.stdout.isatty())


def _make_progress_bar(*, cfg, total: int, desc: str):
    if not _should_show_progress(cfg=cfg, total=total):
        return _NullProgressBar()
    from tqdm import tqdm

    return tqdm(total=total, desc=desc, disable=False)


def _normalize_diversify_group_by(value: object) -> str:
    raw = str(value or "").strip()
    return raw or "none"


def _resolve_group_cap_settings(cfg) -> tuple[str, bool, int, str, bool]:
    diversify_group_by = _normalize_diversify_group_by(getattr(cfg.portfolio, "diversify_group_by", "none"))
    enable_group_diversify = bool(getattr(cfg.portfolio, "enable_group_diversify", False))
    max_per_group_per_day = int(getattr(cfg.portfolio, "max_per_group_per_day", 0) or 0)
    group_cap_fallback = str(getattr(cfg.portfolio, "group_cap_fallback", "relax") or "").strip().lower() or "relax"
    use_group_cap = enable_group_diversify and max_per_group_per_day > 0 and diversify_group_by.lower() != "none"
    return (diversify_group_by, enable_group_diversify, max_per_group_per_day, group_cap_fallback, use_group_cap)


def _resolve_segment_end(
    meta: Dict[str, Any],
    *,
    idx: int,
    last_allowed_idx: int,
    sell_timing: str,
    buy_timing: str = "next_open",
    shift_t1_sell: bool = False,
    allow_intraday: bool = False,
    cons_cfg: object = None,
) -> tuple[int, bool, bool]:
    sell_pos_arr = meta["sell_pos"]
    next_sell_ptr = int(np.searchsorted(sell_pos_arr, idx + 1, side="left"))
    if next_sell_ptr >= len(sell_pos_arr):
        return last_allowed_idx, True, False
    natural_sell_idx = int(sell_pos_arr[next_sell_ptr])
    if natural_sell_idx > last_allowed_idx:
        return last_allowed_idx, True, False
    sell_timing_norm = str(sell_timing).strip().lower()
    defer_sell_to_end = False
    if sell_timing_norm == "next_open":
        if natural_sell_idx < last_allowed_idx:
            natural_sell_idx += 1
        else:
            return last_allowed_idx, True, False
    elif sell_timing_norm == "signal_close":
        entry_idx = idx if str(buy_timing).strip().lower() == "signal_close" else idx + 1
        if natural_sell_idx == entry_idx and (bool(shift_t1_sell) or (not bool(allow_intraday))):
            shifted_idx = natural_sell_idx + 1
            if shifted_idx <= last_allowed_idx:
                natural_sell_idx = shifted_idx
                defer_sell_to_end = True
            else:
                return last_allowed_idx, True, False
    price_column = "open" if sell_timing_norm == "next_open" else "close"
    allowed, _ = check_execution_quote_at(
        meta, idx=natural_sell_idx, price_type=price_column, side="sell", constraints=cons_cfg
    )
    if allowed:
        return natural_sell_idx, False, defer_sell_to_end
    # Rejected exits remain pending until a later executable open. Price,
    # volume, board/ST limits and pre_close use the same rules as accounting.
    for retry_idx in range(natural_sell_idx + 1, last_allowed_idx + 1):
        allowed, _ = check_execution_quote_at(meta, idx=retry_idx, price_type="open", side="sell", constraints=cons_cfg)
        if allowed:
            return retry_idx, False, False
    return last_allowed_idx, True, False


def _build_price_meta(
    code: str, *, quote_store: QuoteStore, selection: SelectionBatch, full_window_end_np: np.datetime64
) -> Dict[str, Any]:
    stock_id = quote_store.stock_id(code)
    stock_slice = quote_store.index.stock_slice(stock_id)
    dates = quote_store.index.trade_dates[stock_slice]
    sell_mask = selection.final_sell[stock_slice]
    sell_pos = np.flatnonzero(sell_mask)
    dirs: np.ndarray = np.full(len(dates), "", dtype=object)
    dirs[sell_pos] = DIRECTION_SELL
    stock_names = quote_store.columns.get("stock_name")
    eligibility = quote_store.columns.get(COL_UNIVERSE_ELIGIBLE)
    meta = {
        "stock_code": code,
        "dates": dates,
        "stock_codes": quote_store.stock_code_by_row[stock_slice],
        "open": quote_store.column("open")[stock_slice],
        "close": quote_store.column("close")[stock_slice],
        "high": quote_store.column("high")[stock_slice],
        "low": quote_store.column("low")[stock_slice],
        "pre_close": (quote_store.column("pre_close")[stock_slice] if "pre_close" in quote_store.columns else None),
        "up_limit": (quote_store.column("up_limit")[stock_slice] if "up_limit" in quote_store.columns else None),
        "down_limit": (quote_store.column("down_limit")[stock_slice] if "down_limit" in quote_store.columns else None),
        "dir": dirs,
        "volume": (quote_store.column("volume")[stock_slice] if "volume" in quote_store.columns else None),
        "sell_pos": sell_pos,
        "last_idx": int(len(dates) - 1),
        "window_last_idx": int(np.searchsorted(dates, full_window_end_np, side="right")) - 1,
        "stock_names": stock_names[stock_slice] if stock_names is not None else None,
        "universe_eligible": eligibility[stock_slice] if eligibility is not None else None,
    }
    return meta


def _build_allocation_slots(
    *, trade_days: list[pd.Timestamp], num_j: int, num_i: int, fill_all_init: bool, out_cols: tuple[str, ...]
) -> tuple[dict[str, SlotRows], list[str], list[SlotRows]]:
    dfs_rows: dict[str, SlotRows] = {}
    keys: list[str] = []

    for j in range(1, num_j + 1):
        init_dates = trade_days[:1] if fill_all_init else (trade_days[:j] if len(trade_days) >= j else trade_days)
        for i in range(1, num_i + 1):
            key = f"df_{j}_{i}"
            keys.append(key)
            dfs_rows[key] = SlotRows.initialize(init_dates, out_cols)

    return dfs_rows, keys, [dfs_rows[key] for key in keys]


def _selection_records_by_date(
    selection: SelectionBatch,
    quote_store: QuoteStore,
    *,
    trade_days,
    buy_timing: str,
    use_group_cap: bool,
    diversify_group_by: str,
) -> tuple[dict[pd.Timestamp, tuple[tuple[str, str], ...]], list[pd.Timestamp], int, int]:
    trade_days_idx = normalize_trade_days_index(trade_days, name="trade_days")
    if trade_days_idx.empty:
        raise DataValidationError("trade_days 过滤后为空。")
    allowed_days = trade_days_idx.to_numpy(dtype="datetime64[ns]", copy=False)
    last_day = allowed_days[-1]

    group_name = _normalize_diversify_group_by(diversify_group_by)
    group_values = resolve_group_values(quote_store, use_group_cap=use_group_cap, group_name=group_name)
    selected = filter_selection_rows(
        selection.selected_rows,
        label="selected",
        quote_store=quote_store,
        allowed_days=allowed_days,
        last_day=last_day,
        buy_timing=buy_timing,
    )
    candidate_source = selection.candidate_rows[~np.isin(selection.candidate_rows, selection.selected_rows)]
    candidates = filter_selection_rows(
        candidate_source,
        label="candidate",
        quote_store=quote_store,
        allowed_days=allowed_days,
        last_day=last_day,
        buy_timing=buy_timing,
    )
    if selected.terminal_dropped:
        log_warn(
            "窗口末日信号无法 next_open 执行："
            f"已过滤 {selected.terminal_dropped} 条 trade_date={pd.Timestamp(last_day).strftime('%Y-%m-%d')}。"
        )
    if candidates.terminal_dropped:
        log_warn(
            "窗口末日候补信号无法 next_open 执行："
            f"已过滤 {candidates.terminal_dropped} 条 trade_date={pd.Timestamp(last_day).strftime('%Y-%m-%d')}。"
        )

    state = SelectionRecordState(
        quote_store=quote_store, diversify_group_by=diversify_group_by, group_values=group_values
    )
    state.append_rows(selected.rows)
    state.append_rows(candidates.rows)
    return (state.freeze(), trade_days_idx.to_list(), selected.terminal_dropped, candidates.terminal_dropped)


def _prepare_allocation_inputs(
    *, selection: SelectionBatch, quote_store: QuoteStore, trade_days, execution_policy, cfg, spec
) -> AllocationInputs:
    if execution_policy is None:
        raise DataValidationError("execution_policy 不能为空：请显式传入 execution_policy。")
    if cfg is None:
        raise DataValidationError("build_trade_segments 需要显式传入 cfg。")
    allow_missing_stock_data = bool(cfg.run.allow_missing_stock_data)
    log_info("生成滚动交易列表中...")
    if not isinstance(selection, SelectionBatch):
        raise DataValidationError("build_trade_segments requires SelectionBatch")
    if not isinstance(quote_store, QuoteStore):
        raise DataValidationError("build_trade_segments requires QuoteStore")
    if not len(selection.selected_rows):
        raise DataValidationError("SelectionBatch.selected_rows 为空。")
    if spec is None:
        raise DataValidationError("build_trade_segments 需要显式传入 spec。")
    buy_timing = str(getattr(execution_policy, "buy_timing", "")).strip().lower() or "next_open"
    sell_timing = str(getattr(execution_policy, "sell_timing", "")).strip().lower() or "signal_close"
    diversify_group_by, _, max_per_group_per_day, group_cap_fallback, use_group_cap = _resolve_group_cap_settings(cfg)
    signals_by_date, trade_days_list, _, _ = _selection_records_by_date(
        selection,
        quote_store,
        trade_days=trade_days,
        buy_timing=buy_timing,
        use_group_cap=use_group_cap,
        diversify_group_by=diversify_group_by,
    )
    full_window_end_ts = pd.Timestamp(trade_days_list[-1]).normalize()
    next_date_map, trade_days_np, trade_day_index, full_window_end_np, _ = build_trade_day_runtime(
        trade_days=trade_days_list, full_window_end_ts=full_window_end_ts
    )
    num_j = int(spec.portfolio_num_j)
    num_i = int(spec.portfolio_num_i)
    empty_reentry_mode = str(getattr(cfg.portfolio, "empty_reentry_mode", "fill_all")).strip().lower() or "fill_all"
    slot_assignment_mode = str(getattr(cfg.portfolio, "slot_assignment_mode", "fixed")).strip().lower() or "fixed"
    if slot_assignment_mode not in {"fixed", "round_robin"}:
        raise DataValidationError(
            f"portfolio.slot_assignment_mode 仅支持 fixed/round_robin，当前为 {slot_assignment_mode!r}。"
        )
    return AllocationInputs(
        cfg=cfg,
        selection=selection,
        quote_store=quote_store,
        input_signal_rows=len(selection.selected_rows),
        prepared_signal_rows=sum(len(values) for values in signals_by_date.values()),
        signals_by_date=signals_by_date,
        trade_days=trade_days_list,
        next_date_map=next_date_map,
        trade_days_np=trade_days_np,
        trade_day_index=trade_day_index,
        full_window_end_np=full_window_end_np,
        buy_timing=buy_timing,
        sell_timing=sell_timing,
        shift_t1_sell=bool(getattr(execution_policy, "shift_t1_sell", False)),
        allow_intraday=bool(getattr(execution_policy, "allow_intraday", False)),
        allow_missing_stock_data=allow_missing_stock_data,
        empty_reentry_mode=empty_reentry_mode,
        slot_assignment_mode=slot_assignment_mode,
        diversify_group_by=diversify_group_by,
        max_per_group_per_day=max_per_group_per_day,
        group_cap_fallback=group_cap_fallback,
        use_group_cap=use_group_cap,
        num_j=num_j,
        num_i=num_i,
        cons_cfg=cfg.trade_constraints,
        out_cols=(
            COL_TRADE_DATE,
            COL_STOCK_CODE,
            "open",
            "close",
            "high",
            "low",
            SIGNAL_COL_DIRECTION,
            "volume",
            "pre_close",
            "up_limit",
            "down_limit",
            "stock_name",
        ),
    )


def _get_cached_price_meta(
    inputs: AllocationInputs,
    cache: dict[str, dict[str, Any]],
    code: str,
    *,
    stage_measure: Callable[[str], AbstractContextManager[None]] | None = None,
) -> dict[str, Any]:
    meta = cache.get(code)
    if meta is None:
        with nullcontext() if stage_measure is None else stage_measure("engine_quote_prepare"):
            meta = _build_price_meta(
                code,
                quote_store=inputs.quote_store,
                selection=inputs.selection,
                full_window_end_np=inputs.full_window_end_np,
            )
        cache[code] = meta
    return meta


def _initialize_allocation_state(
    inputs: AllocationInputs, *, stage_measure: Callable[[str], AbstractContextManager[None]] | None = None
) -> tuple[AllocationState, AllocationDiagnostics]:
    dfs_rows, keys, rows_list = _build_allocation_slots(
        trade_days=inputs.trade_days,
        num_j=inputs.num_j,
        num_i=inputs.num_i,
        fill_all_init=inputs.empty_reentry_mode == "fill_all",
        out_cols=inputs.out_cols,
    )
    price_meta_cache: dict[str, dict[str, Any]] = {}
    hard_constraint = HardRuleConstraint(buy_timing=inputs.buy_timing)
    diversify_constraint = (
        DiversifyConstraint(max_per_group=inputs.max_per_group_per_day) if inputs.use_group_cap else None
    )
    state = AllocationState(
        dfs_rows=dfs_rows,
        keys=keys,
        rows_list=rows_list,
        avail_by_day_idx=[[] for _ in inputs.trade_days_np],
        reentry_controller=EmptyReentryController(
            mode=inputs.empty_reentry_mode, num_j=inputs.num_j, num_i=inputs.num_i
        ),
        price_meta_cache=price_meta_cache,
        get_price_meta=partial(_get_cached_price_meta, inputs, price_meta_cache, stage_measure=stage_measure),
        resolve_segment_end=partial(
            _resolve_segment_end,
            buy_timing=inputs.buy_timing,
            shift_t1_sell=inputs.shift_t1_sell,
            allow_intraday=inputs.allow_intraday,
            cons_cfg=inputs.cons_cfg,
        ),
        check_meta=hard_constraint.check_meta,
        check_group=(diversify_constraint.check_group if diversify_constraint is not None else None),
    )
    _prime_slot_schedule(
        rows_list=state.rows_list, trade_day_index=inputs.trade_day_index, avail_by_day_idx=state.avail_by_day_idx
    )
    diagnostics = AllocationDiagnostics(
        input_signal_rows=inputs.input_signal_rows,
        prepared_signal_rows=inputs.prepared_signal_rows,
        trade_day_count=len(inputs.trade_days),
        slot_count=len(state.keys),
        buy_timing=inputs.buy_timing,
        sell_timing=inputs.sell_timing,
    )
    return state, diagnostics


def _process_trade_days(
    inputs: AllocationInputs,
    state: AllocationState,
    diagnostics: AllocationDiagnostics,
    *,
    check_cancelled: Callable[[], None] | None = None,
) -> None:
    from ..execution_state_machine import ExecutionPhase, ExecutionStateMachine

    slot_count = len(state.keys)
    total = len(inputs.trade_days) * slot_count
    transition_owner = AllocationTransitionOwner(inputs, state, diagnostics)
    with _make_progress_bar(cfg=inputs.cfg, total=total, desc="处理中") as pbar:
        day_index = {pd.Timestamp(day).normalize(): index for index, day in enumerate(inputs.trade_days)}

        def _process_and_update(date: pd.Timestamp, _date_np: np.datetime64) -> None:
            transition_owner.process_trade_day(day_index[date])
            pbar.update(slot_count)

        ExecutionStateMachine(
            trade_days=inputs.trade_days,
            phases=(ExecutionPhase("allocation_transition", _process_and_update),),
            check_cancelled=check_cancelled,
        ).run()


def build_trade_segments(
    *,
    selection: SelectionBatch,
    quote_store: QuoteStore,
    trade_days: Optional[pd.DatetimeIndex | list[pd.Timestamp] | pd.DataFrame] = None,
    execution_policy=None,
    cfg=None,
    spec=None,
    check_cancelled: Callable[[], None] | None = None,
    stage_measure: Callable[[str], AbstractContextManager[None]] | None = None,
) -> AllocationBuildResult:
    if check_cancelled is not None:
        check_cancelled()
    measure = nullcontext if stage_measure is None else stage_measure
    with measure("engine_allocation_prepare"):
        inputs = _prepare_allocation_inputs(
            selection=selection,
            quote_store=quote_store,
            trade_days=trade_days,
            execution_policy=execution_policy,
            cfg=cfg,
            spec=spec,
        )
        state, diagnostics = _initialize_allocation_state(inputs, stage_measure=stage_measure)
    with measure("engine_allocation_days"):
        _process_trade_days(inputs, state, diagnostics, check_cancelled=check_cancelled)
    with measure("engine_allocation_projection"):
        return AllocationResultProjector(inputs, state, diagnostics).build()


__all__ = ["build_trade_segments"]
