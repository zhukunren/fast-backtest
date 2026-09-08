"""Signal-time finalization and deterministic TopN ranking."""
from __future__ import annotations

from collections.abc import Iterable
from concurrent.futures import Executor
import math

import numpy as np
import pandas as pd

from core.exceptions import DataValidationError
from core.schema import normalize_sort_spec

from core.panel_contracts import SelectionBatch
from core.panel_native import ColumnStore, PanelView, PricePanel
from .selection_helpers import (
    buy_timing as _buy_timing,
    coerce_aligned_flag as _coerce_aligned_flag,
    normalized_timestamp as _normalized_timestamp,
    readonly as _readonly,
    select_date_rows as _select_date_rows,
)


def finalize_raw_signals(
    panel: PricePanel,
    store: ColumnStore,
    *,
    buy_raw: np.ndarray,
    sell_raw: np.ndarray,
    spec: object,
    execution_policy,
    start_eval: object | None,
    end_eval: object | None,
    additional_buy_mask: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, dict[str, int | str]]:
    """Apply framework-owned window, timing, and terminal-buy rules once."""
    row_count = panel.row_count
    buy = np.asarray(buy_raw)
    sell = np.asarray(sell_raw)
    if buy.dtype != np.dtype(bool) or sell.dtype != np.dtype(bool):
        raise DataValidationError("raw signal arrays must use bool dtype")
    if buy.ndim != 1 or sell.ndim != 1 or len(buy) != row_count or len(sell) != row_count:
        raise DataValidationError("raw signal arrays must align with every panel row")
    # np.asarray() already copied if needed; explicit copy only if we modify in-place below
    buy = buy.copy()
    sell = sell.copy()
    dates = panel.index.trade_dates
    start = _normalized_timestamp(start_eval)
    end = _normalized_timestamp(end_eval)
    inside = np.ones(row_count, dtype=bool)
    if start is not None:
        inside &= dates >= start
    if end is not None:
        inside &= dates <= end
    buy &= inside
    sell &= inside
    if panel.universe_eligible is not None:
        buy &= panel.universe_eligible

    view = PanelView(panel, store)
    if bool(getattr(spec, "use_index_timing", False)):
        if "time_ok" not in view.column_names:
            raise DataValidationError(
                "panel-native index timing requires an aligned time_ok column"
            )
        buy &= _coerce_aligned_flag(
            view.column("time_ok"),
            name="time_ok",
            row_count=row_count,
        )
    if additional_buy_mask is not None:
        mask = np.asarray(additional_buy_mask)
        if mask.dtype != np.dtype(bool) or mask.ndim != 1 or len(mask) != row_count:
            raise DataValidationError("additional_buy_mask must be an aligned bool array")
        buy &= mask

    timing = _buy_timing(execution_policy)
    terminal_removed = 0
    if timing == "next_open":
        terminal = dates >= end if end is not None else np.zeros(row_count, dtype=bool)
        terminal_removed = int(np.count_nonzero(buy & terminal))
        buy &= ~terminal
    return (
        _readonly(buy, dtype=np.dtype(bool)),
        _readonly(sell, dtype=np.dtype(bool)),
        {
            "inside_window_rows": int(inside.sum()),
            "terminal_buy_removed": terminal_removed,
            "buy_timing": timing,
        },
    )


def _candidate_factor(cfg) -> float:
    value = float(getattr(getattr(cfg, "run", None), "topn_candidate_factor", 1.0) or 1.0)
    if not math.isfinite(value) or value < 1.0:
        raise DataValidationError(
            f"topn_candidate_factor={value!r} must be finite and >= 1.0"
        )
    return value


def select_topn_rows(
    panel: PricePanel,
    store: ColumnStore,
    buy_rows: np.ndarray,
    *,
    spec: object,
    cfg,
    parallel_executor: Executor | None = None,
    parallel_workers: int = 1,
) -> tuple[np.ndarray, np.ndarray, dict[str, object]]:
    """Rank candidates using only signal-time rows and scores."""
    rows = np.asarray(buy_rows, dtype=np.int64)
    sort_spec = normalize_sort_spec(getattr(spec, "sort_spec", ()), allow_empty=False)
    view = PanelView(panel, store)
    missing = sorted({name for name, _ in sort_spec} - set(view.column_names), key=str.casefold)
    if missing:
        raise DataValidationError(f"TopN sort_spec columns missing: {missing}")
    top_n = int(getattr(spec, "top_n", 0))
    if top_n <= 0:
        raise DataValidationError("TopN requires top_n > 0")
    candidate_n = max(int(math.ceil(top_n * _candidate_factor(cfg))), top_n)
    row_mask = np.zeros(panel.row_count, dtype=bool)
    row_mask[rows] = True
    if parallel_executor is not None and int(parallel_workers) > 1:
        from .selection_parallel import select_date_results

        date_results = select_date_results(
            panel,
            view,
            row_mask,
            sort_spec,
            candidate_n,
            top_n,
            executor=parallel_executor,
            workers=parallel_workers,
        )
    else:
        date_results = [
            _select_date_rows(
                panel,
                view,
                row_mask,
                sort_spec,
                candidate_n,
                top_n,
                date_id,
            )
            for date_id in range(len(panel.index.date_offsets) - 1)
        ]
    candidates = [item[1] for item in date_results if len(item[1])]
    selected = [item[2] for item in date_results if len(item[2])]
    daily_counts = [item[3] for item in date_results if item[3] is not None]
    candidate_rows = (
        np.concatenate(candidates).astype(np.int64, copy=False)
        if candidates
        else np.empty(0, dtype=np.int64)
    )
    selected_rows = (
        np.concatenate(selected).astype(np.int64, copy=False)
        if selected
        else np.empty(0, dtype=np.int64)
    )
    return (
        _readonly(candidate_rows, dtype=np.dtype(np.int64)),
        _readonly(selected_rows, dtype=np.dtype(np.int64)),
        {
            "candidate_n": candidate_n,
            "top_n": top_n,
            "daily_counts": tuple(daily_counts),
            "sort_spec": tuple(sort_spec),
        },
    )


def build_selection(
    panel: PricePanel,
    store: ColumnStore,
    *,
    buy_raw: np.ndarray,
    sell_raw: np.ndarray,
    spec: object,
    cfg,
    execution_policy,
    start_eval: object | None,
    end_eval: object | None,
    trade_days: Iterable[object] | None = None,
    board_keep_mask: np.ndarray | None = None,
    parallel_executor: Executor | None = None,
    parallel_workers: int = 1,
) -> SelectionBatch:
    additional_mask = board_keep_mask
    view = PanelView(panel, store)
    if additional_mask is None and bool(
        getattr(spec, "use_board_timing", False)
        or getattr(spec, "require_board_member", False)
    ):
        if "board_time_ok" not in view.column_names:
            raise DataValidationError(
                "panel-native board filtering requires an aligned board_time_ok column"
            )
        additional_mask = _coerce_aligned_flag(
            view.column("board_time_ok"),
            name="board_time_ok",
            row_count=panel.row_count,
        )
    final_buy, final_sell, final_diagnostics = finalize_raw_signals(
        panel,
        store,
        buy_raw=buy_raw,
        sell_raw=sell_raw,
        spec=spec,
        execution_policy=execution_policy,
        start_eval=start_eval,
        end_eval=end_eval,
        additional_buy_mask=additional_mask,
    )
    buy_rows = np.flatnonzero(final_buy).astype(np.int64, copy=False)
    if trade_days is not None:
        allowed_days = np.asarray(
            [np.datetime64(pd.Timestamp(value).normalize(), "ns") for value in trade_days],
            dtype="datetime64[ns]",
        )
        buy_rows = buy_rows[np.isin(panel.index.trade_dates[buy_rows], allowed_days)]
    candidate_rows, selected_rows, topn_diagnostics = select_topn_rows(
        panel,
        store,
        buy_rows,
        spec=spec,
        cfg=cfg,
        parallel_executor=parallel_executor,
        parallel_workers=parallel_workers,
    )
    return SelectionBatch(
        buy_rows=buy_rows,
        candidate_rows=candidate_rows,
        selected_rows=selected_rows,
        final_buy=final_buy,
        final_sell=final_sell,
        diagnostics={
            "finalization": final_diagnostics,
            "topn": topn_diagnostics,
        },
    )


__all__ = [
    "build_selection",
    "finalize_raw_signals",
    "select_topn_rows",
]
