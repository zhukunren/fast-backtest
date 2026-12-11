"""Shared timing and aligned-array helpers for panel selection."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from core.exceptions import DataValidationError
from core.market.flags import coerce_timing_flag_series
from core.numerics.array_ops import group_offsets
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
    return coerce_timing_flag_series(series, column_name=name, error_cls=DataValidationError).to_numpy(
        dtype=bool, copy=False
    )


def _validate_sort_column(values: np.ndarray, *, name: str) -> np.ndarray:
    array = np.asarray(values)
    if np.issubdtype(array.dtype, np.bool_) or np.issubdtype(array.dtype, np.complexfloating):
        raise DataValidationError(f"TopN sort column {name!r} must contain real numbers")
    if not np.issubdtype(array.dtype, np.number):
        raise DataValidationError(f"TopN sort column {name!r} must contain numeric values")
    return array.astype(np.float64, copy=False)


def _stable_sort_rows(rows: np.ndarray, *, view: PanelView, sort_spec: list[tuple[str, bool]]) -> np.ndarray:
    ordered = np.asarray(rows, dtype=np.int64).copy()
    # date_rows starts in normalized stock-code order, the final tie-break.
    for name, ascending in reversed(sort_spec):
        # Slice before conversion: non-float64 columns must not copy the whole
        # panel once per date/key (or once per concurrent date worker).
        values = _validate_sort_column(view.column(name)[ordered], name=name)
        finite = np.isfinite(values)
        finite_positions = np.flatnonzero(finite)
        missing_positions = np.flatnonzero(~finite)
        finite_values = values[finite]
        keys = finite_values if ascending else -finite_values
        value_order = np.argsort(keys, kind="stable")
        ordered = np.concatenate((ordered[finite_positions[value_order]], ordered[missing_positions]))
    return ordered


def _argpartition_candidate_rows(
    rows: np.ndarray, *, view: PanelView, sort_spec: list[tuple[str, bool]], candidate_n: int
) -> np.ndarray:
    """Use the primary key to bound the exact stable sort."""
    ordered_rows = np.asarray(rows, dtype=np.int64)
    if len(ordered_rows) <= candidate_n:
        return ordered_rows
    primary_name, ascending = sort_spec[0]
    values = _validate_sort_column(view.column(primary_name)[ordered_rows], name=primary_name)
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
    bounded = _argpartition_candidate_rows(available, view=view, sort_spec=sort_spec, candidate_n=candidate_n)
    ordered = _stable_sort_rows(bounded, view=view, sort_spec=sort_spec)
    date_candidates = ordered[:candidate_n]
    date_selected = date_candidates[:top_n]
    return (date_id, date_candidates, date_selected, (date_id, len(ordered), len(date_candidates), len(date_selected)))


def select_batched_numeric_rows(
    panel: Any, view: PanelView, row_mask: np.ndarray, sort_spec: list[tuple[str, bool]], candidate_n: int, top_n: int
) -> tuple[np.ndarray, np.ndarray, tuple[tuple[int, int, int, int], ...]] | None:
    """Rank sparse numeric candidates with a single stable sort across dates."""
    columns = [view.column(name) for name, _ in sort_spec]
    if any(column.dtype.kind not in "iuf" for column in columns):
        return None
    date_order = panel.index.rows_by_date
    rows = date_order[row_mask[date_order]]
    dates = panel.index.date_id_by_row[rows]
    priorities = []
    for column, (_, ascending) in zip(columns, sort_spec, strict=True):
        values = column[rows].astype(np.float64, copy=False)
        priorities.append(np.where(np.isfinite(values), values if ascending else -values, np.inf))

    # Within a complete date cross-section lexsort preserves the positional
    # order of equal scores, including the stock-code tie-break.
    order = np.lexsort((*reversed(priorities), dates))
    dates = dates[order]
    rows = rows[order]
    offsets = group_offsets(dates)
    starts = offsets[:-1]
    widths = np.diff(offsets)
    ranks = np.arange(len(rows)) - np.repeat(starts, widths)
    primary = priorities[0][order]
    finite_counts = np.add.reduceat(np.isfinite(primary), starts, dtype=np.int64)
    bounded = (widths > candidate_n) & (finite_counts >= candidate_n)
    ordered_counts = widths.copy()
    if bounded.any():
        # Preserve the reference argpartition diagnostic, which counts the
        # entire finite primary-score tie at the cutoff before final sorting.
        boundaries = primary[starts + np.minimum(widths - 1, candidate_n - 1)]
        within = primary <= np.repeat(boundaries, widths)
        ordered_counts[bounded] = np.add.reduceat(within, starts, dtype=np.int64)[bounded]
    daily_counts = tuple(
        zip(
            dates[starts].tolist(),
            ordered_counts.tolist(),
            np.minimum(widths, candidate_n).tolist(),
            np.minimum(widths, top_n).tolist(),
            strict=True,
        )
    )
    return rows[ranks < candidate_n], rows[ranks < top_n], daily_counts


__all__ = [
    "_argpartition_candidate_rows",
    "_stable_sort_rows",
    "buy_timing",
    "coerce_aligned_flag",
    "normalized_timestamp",
    "readonly",
    "select_batched_numeric_rows",
    "select_date_rows",
]
