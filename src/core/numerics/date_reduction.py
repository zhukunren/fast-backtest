"""Shared date-major staging for independent cross-sectional reductions.

One date block gathers each required input once, evaluates all its requested
statistics/ranks, and writes disjoint output rows. Temporal state belongs to
the caller and is applied only after all complete-date tasks have finished.
"""

from __future__ import annotations

from concurrent.futures import wait
from threading import Lock

import numpy as np

from core.numerics.array_ops import group_index, rank_values

_NATIVE_KERNEL = None
_NATIVE_LOCK = Lock()
_OPERATIONS = {"median": 0, "positive_ratio": 1, "threshold_ratio": 2, "below_ratio": 3, "std": 4}
_CANCELLATION_SCALE = np.sqrt(np.finfo(np.float64).eps)


def _std_exact(valid):
    if len(valid) < 2:
        return np.nan
    low, high = float(np.min(valid)), float(np.max(valid))
    if low == high:
        return 0.0
    # Center narrowly dispersed samples before variance updates can lose
    # precision to the common offset. Keep the ordinary reducer's rounding.
    origin = float(valid[0]) if high - low < max(abs(low), abs(high)) * _CANCELLATION_SCALE else 0.0
    mean = squared = compensation = 0.0
    for count, value in enumerate(valid, 1):
        centered = float(value) - origin
        previous_mean = mean - compensation
        adjusted = centered - compensation
        delta = adjusted - mean
        compensation = delta + mean - adjusted
        mean += delta / count
        squared += (centered - previous_mean) * (centered - mean)
    return np.sqrt(squared / (len(valid) - 1))


def _build_native_kernel():
    from numba import njit

    std = njit(nogil=True, cache=True)(_std_exact)

    @njit(nogil=True, cache=True)
    def compute(packed, offsets, stat_fields, operations, thresholds, rank_fields):
        count = len(offsets) - 1
        statistics = np.full((len(stat_fields), count), np.nan)
        ranks = np.full((len(rank_fields), packed.shape[1]), np.nan)
        for date in range(count):
            first, stop = offsets[date], offsets[date + 1]
            for item in range(len(stat_fields)):
                sample = packed[stat_fields[item], first:stop]
                operation = operations[item]
                if operation in (1, 2, 3):
                    total = 0
                    threshold = 0.0 if operation == 1 else thresholds[item]
                    for value in sample:
                        total += int(value < threshold if operation == 3 else value > threshold)
                    statistics[item, date] = total / len(sample)
                else:
                    valid = sample[np.isfinite(sample)]
                    if len(valid):
                        statistics[item, date] = np.median(valid) if operation == 0 else std(valid)
            for item in range(len(rank_fields)):
                sample = packed[rank_fields[item], first:stop]
                positions = np.nonzero(np.isfinite(sample))[0]
                finite = sample[positions]
                order = np.argsort(finite, kind="mergesort")
                start = 0
                while start < len(order):
                    end = start + 1
                    while end < len(order) and finite[order[end]] == finite[order[start]]:
                        end += 1
                    rank = ((start + 1 + end) / 2.0) / len(order)
                    for index in range(start, end):
                        ranks[item, first + positions[order[index]]] = rank
                    start = end
        return statistics, ranks

    return compute


def _native_kernel():
    global _NATIVE_KERNEL
    if _NATIVE_KERNEL is None:
        with _NATIVE_LOCK:
            if _NATIVE_KERNEL is None:
                try:
                    _NATIVE_KERNEL = _build_native_kernel()
                except ImportError:
                    _NATIVE_KERNEL = False
    return _NATIVE_KERNEL


class DateReductionExecutor:
    def __init__(
        self, values, date_ids, reducer, *, executor=None, workers=1, diagnostics=None, native_reductions=False
    ):
        self.values = values
        self.date_ids = np.asarray(date_ids)
        self.order, self.offsets = group_index(self.date_ids)
        self.dates = self.date_ids[self.order[self.offsets[:-1]]]
        self.positions = np.empty(len(self.date_ids), dtype=np.int64)
        self.positions[self.order] = np.repeat(np.arange(len(self.dates)), np.diff(self.offsets))
        self.positions.setflags(write=False)
        self.reducer = reducer
        self.executor = executor
        self.workers = max(1, int(workers))
        self.diagnostics = diagnostics
        self.native_reductions = bool(native_reductions)

    def broadcast(self, daily):
        """Reuse one canonical row-to-date map for every output column."""
        values = np.asarray([daily.get(int(date), np.nan) for date in self.dates], dtype=np.float64)
        return values[self.positions]

    def execute(self, specifications, rank_columns=()):
        """Return per-date scalar series and canonical-row rank arrays."""
        count = len(self.dates)
        statistics = {name: np.full(count, np.nan) for name, _, _, _ in specifications}
        ranks = {name: np.full(len(self.date_ids), np.nan) for name, _ in rank_columns}
        fields = tuple(dict.fromkeys([item[1] for item in specifications] + [item[1] for item in rank_columns]))
        if any(item[2] in {"threshold_ratio", "below_ratio"} and item[3] is None for item in specifications):
            raise ValueError("threshold ratios require threshold")
        native = (
            _native_kernel()
            if self.native_reductions and all(item[2] in _OPERATIONS for item in specifications)
            else False
        )
        field_ids = {name: index for index, name in enumerate(fields)}
        stat_fields = np.asarray([field_ids[item[1]] for item in specifications], dtype=np.int64)
        operations = np.asarray([_OPERATIONS.get(item[2], -1) for item in specifications], dtype=np.int64)
        thresholds = np.asarray([np.nan if item[3] is None else item[3] for item in specifications])
        rank_fields = np.asarray([field_ids[item[1]] for item in rank_columns], dtype=np.int64)
        actual = min(self.workers, count) if self.executor is not None else 1

        def compute(first, stop):
            row_start, row_end = int(self.offsets[first]), int(self.offsets[stop])
            block_rows = self.order[row_start:row_end]
            if native:
                packed = np.empty((len(fields), len(block_rows)), dtype=np.float64)
                for name, index in field_ids.items():
                    packed[index] = self.values[name][block_rows]
                daily, ranked = native(
                    packed, self.offsets[first : stop + 1] - row_start, stat_fields, operations, thresholds, rank_fields
                )
                for index, name in enumerate(statistics):
                    statistics[name][first:stop] = daily[index]
                for index, name in enumerate(ranks):
                    ranks[name][block_rows] = ranked[index]
                return
            packed = {name: np.asarray(self.values[name][block_rows], dtype=np.float64) for name in fields}
            for position in range(first, stop):
                start, end = int(self.offsets[position]) - row_start, int(self.offsets[position + 1]) - row_start
                rows = block_rows[start:end]
                samples = {name: array[start:end] for name, array in packed.items()}
                for name, field, operation, threshold in specifications:
                    sample = samples[field]
                    if operation == "std":
                        statistics[name][position] = _std_exact(sample[np.isfinite(sample)])
                    else:
                        statistics[name][position] = self.reducer(sample, operation, threshold)
                for name, field in rank_columns:
                    sample = samples[field]
                    valid = np.isfinite(sample)
                    if valid.any():
                        order, rank = rank_values(sample[valid], as_percent=True)
                        ranks[name][rows[valid][order]] = rank

        if actual > 1:
            boundaries = np.linspace(0, count, actual + 1, dtype=np.int64)
            futures = [
                self.executor.submit(compute, int(first), int(stop))
                for first, stop in zip(boundaries[:-1], boundaries[1:], strict=True)
            ]
            wait(futures)
            for future in futures:
                future.result()
            if self.diagnostics is not None:
                self.diagnostics["parallel_date_tasks"] += actual
        else:
            compute(0, count)
        daily = {
            name: {int(date): float(value) for date, value in zip(self.dates, series, strict=True)}
            for name, series in statistics.items()
        }
        return daily, ranks
