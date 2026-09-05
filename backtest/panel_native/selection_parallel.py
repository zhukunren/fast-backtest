"""Bounded date-block parallel selection helpers."""
from __future__ import annotations

from concurrent.futures import Executor

import numpy as np

from core.panel_native import PanelView, PricePanel
from .selection_helpers import select_date_rows as _select_date_rows_impl


def _select_date_rows(
    panel: PricePanel,
    view: PanelView,
    row_mask: np.ndarray,
    sort_spec: list[tuple[str, bool]],
    candidate_n: int,
    top_n: int,
    date_id: int,
) -> tuple[int, np.ndarray, np.ndarray, tuple[int, int, int, int] | None]:
    return _select_date_rows_impl(
        panel,
        view,
        row_mask,
        sort_spec,
        candidate_n,
        top_n,
        date_id,
    )


def _date_id_ranges(panel: PricePanel, workers: int) -> list[tuple[int, int]]:
    date_count = len(panel.index.date_offsets) - 1
    actual = min(max(1, int(workers)), max(1, date_count))
    if date_count == 0:
        return [(0, 0)]
    offsets = np.asarray(panel.index.date_offsets, dtype=np.int64)
    boundaries = [0]
    for part in range(1, actual):
        target = int(panel.row_count) * part / actual
        candidate = int(np.searchsorted(offsets, target, side="left"))
        lower = boundaries[-1] + 1
        upper = date_count - (actual - part)
        boundaries.append(max(lower, min(candidate, upper)))
    boundaries.append(date_count)
    return [(int(boundaries[index]), int(boundaries[index + 1])) for index in range(actual)]


def _select_date_block(
    panel: PricePanel,
    view: PanelView,
    row_mask: np.ndarray,
    sort_spec: list[tuple[str, bool]],
    candidate_n: int,
    top_n: int,
    date_start: int,
    date_stop: int,
) -> list[tuple[int, np.ndarray, np.ndarray, tuple[int, int, int, int] | None]]:
    return [
        _select_date_rows(
            panel,
            view,
            row_mask,
            sort_spec,
            candidate_n,
            top_n,
            date_id,
        )
        for date_id in range(date_start, date_stop)
    ]


def select_date_results(
    panel: PricePanel,
    view: PanelView,
    row_mask: np.ndarray,
    sort_spec: list[tuple[str, bool]],
    candidate_n: int,
    top_n: int,
    *,
    executor: Executor | None,
    workers: int,
) -> list[tuple[int, np.ndarray, np.ndarray, tuple[int, int, int, int] | None]]:
    date_count = len(panel.index.date_offsets) - 1
    ranges = _date_id_ranges(panel, workers) if executor is not None and int(workers) > 1 else [(0, date_count)]
    if executor is None or len(ranges) == 1:
        return _select_date_block(
            panel,
            view,
            row_mask,
            sort_spec,
            candidate_n,
            top_n,
            0,
            date_count,
        )
    futures = [
        executor.submit(
            _select_date_block,
            panel,
            view,
            row_mask,
            sort_spec,
            candidate_n,
            top_n,
            date_start,
            date_stop,
        )
        for date_start, date_stop in ranges
    ]
    return [item for future in futures for item in future.result()]


__all__ = ["select_date_results"]
