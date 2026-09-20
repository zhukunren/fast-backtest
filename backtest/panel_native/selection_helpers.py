"""Shared timing and aligned-array helpers for panel selection."""
from __future__ import annotations

import numpy as np
import pandas as pd
from typing import Any

from core.exceptions import DataValidationError
from core.timing_flags import coerce_timing_flag_series
from core.panel_native import PanelView


def readonly(values: np.ndarray, *, dtype: np.dtype | None = None) -> np.ndarray:
    array = np.asarray(values, dtype=dtype)
    if not array.flags.c_contiguous:
        array = np.ascontiguousarray(array)
    array.setflags(write=False)
    return array


def normalized_timestamp(value: object | None) -> np.datetime64 | None:
    if value is None:
        return None
    return np.datetime64(pd.Timestamp(value).normalize(), "ns")


def buy_timing(execution_policy) -> str:
    if execution_policy is None:
        raise DataValidationError("execution_policy is required for signal finalization")
    timing = str(getattr(execution_policy, "buy_timing", "") or "next_open").strip().casefold()
    if timing not in {"next_open", "signal_close"}:
        raise DataValidationError(f"unsupported buy_timing={timing!r}")
    return timing


def coerce_aligned_flag(values: np.ndarray, *, name: str, row_count: int) -> np.ndarray:
    series = pd.Series(values, copy=False)
    if len(series) != row_count:
        raise DataValidationError(f"{name} length does not match panel ({len(series)} vs {row_count})")
    return coerce_timing_flag_series(series, column_name=name, error_cls=DataValidationError).to_numpy(dtype=bool, copy=False)


def _validate_sort_column(
    values: np.ndarray,
    *,
    name: str,
    rows: np.ndarray | None = None,
) -> np.ndarray:
    array = np.asarray(values)
    # float64 无需转换；直接取行，避免新增优化反而拖慢原生类型。
    if array.dtype == np.float64:
        return array if rows is None else array[rows]
    if np.issubdtype(array.dtype, np.bool_) or np.issubdtype(array.dtype, np.complexfloating):
        raise DataValidationError(f"TopN sort column {name!r} must contain real numbers")
    if not np.issubdtype(array.dtype, np.number):
        raise DataValidationError(f"TopN sort column {name!r} must contain numeric values")
    # 类型校验保持在索引之前，但实际转换仅覆盖参与排序的行。
    if rows is not None:
        array = array[rows]
    return array.astype(np.float64, copy=False)


def _stable_sort_rows(
    rows: np.ndarray,
    *,
    view: PanelView,
    sort_spec: list[tuple[str, bool]],
) -> np.ndarray:
    ordered = np.asarray(rows, dtype=np.int64).copy()
    # date_rows starts in normalized stock-code order, the final tie-break.
    for name, ascending in reversed(sort_spec):
        # 先取候选行，再转换类型；避免逐日重复转换整个 Panel。
        values = _validate_sort_column(view.column(name), name=name, rows=ordered)
        finite = np.isfinite(values)
        finite_positions = np.flatnonzero(finite)
        missing_positions = np.flatnonzero(~finite)
        finite_values = values[finite]
        keys = finite_values if ascending else -finite_values
        value_order = np.argsort(keys, kind="stable")
        ordered = np.concatenate(
            (ordered[finite_positions[value_order]], ordered[missing_positions])
        )
    return ordered


def _argpartition_candidate_rows(
    rows: np.ndarray,
    *,
    view: PanelView,
    sort_spec: list[tuple[str, bool]],
    candidate_n: int,
) -> np.ndarray:
    """Use the primary key to bound the exact stable sort."""
    ordered_rows = np.asarray(rows, dtype=np.int64)
    if len(ordered_rows) <= candidate_n:
        return ordered_rows
    primary_name, ascending = sort_spec[0]
    # copy=False 在 dtype 不同时仍会复制，因此必须先缩小到当前候选行。
    values = _validate_sort_column(
        view.column(primary_name), name=primary_name, rows=ordered_rows,
    )
    finite = np.isfinite(values)
    finite_positions = np.flatnonzero(finite)
    if len(finite_positions) < candidate_n:
        return ordered_rows

    finite_values = values[finite]
    keys = finite_values if ascending else -finite_values
    partitioned = np.argpartition(keys, candidate_n - 1)[:candidate_n]
    boundary = float(np.max(keys[partitioned]))
    keep = np.zeros(len(values), dtype=bool)
    finite_keep = keys <= boundary
    keep[finite_positions] = finite_keep
    return ordered_rows[np.flatnonzero(keep)]


def select_date_rows(
    panel: Any,
    view: PanelView,
    row_mask: np.ndarray,
    sort_spec: list[tuple[str, bool]],
    candidate_n: int,
    top_n: int,
    date_id: int,
) -> tuple[int, np.ndarray, np.ndarray, tuple[int, int, int, int] | None]:
    date_rows = panel.index.date_rows(date_id)
    available = date_rows[row_mask[date_rows]]
    if not len(available):
        return date_id, np.empty(0, dtype=np.int64), np.empty(0, dtype=np.int64), None
    bounded = _argpartition_candidate_rows(
        available,
        view=view,
        sort_spec=sort_spec,
        candidate_n=candidate_n,
    )
    ordered = _stable_sort_rows(bounded, view=view, sort_spec=sort_spec)
    date_candidates = ordered[:candidate_n]
    date_selected = date_candidates[:top_n]
    return date_id, date_candidates, date_selected, (
        date_id,
        len(ordered),
        len(date_candidates),
        len(date_selected),
    )


__all__ = [
    "_argpartition_candidate_rows",
    "_stable_sort_rows",
    "buy_timing",
    "coerce_aligned_flag",
    "normalized_timestamp",
    "readonly",
    "select_date_rows",
]
