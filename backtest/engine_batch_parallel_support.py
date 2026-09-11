"""Resource checks and stock-range helpers for the panel execution runtime."""
from __future__ import annotations

from dataclasses import dataclass
from importlib import import_module
import os

import numpy as np
import pandas as pd

from backtest.panel_native import ColumnStore, PricePanel
from core import resolve_worker_count
from core.exceptions import ConfigurationError, DataValidationError


_LARGE_PANEL_ROW_THRESHOLD = 100_000
_MAX_PARTITIONS = 32
_PARALLEL_MEMORY_GUARD_ROWS = 1_000_000
_PARALLEL_PARENT_MEMORY_RESERVE = 1 * 1024**3
_PARALLEL_WORKER_MEMORY_RESERVE = 2 * 1024**3


def _panel_frame_memory_bytes(frame: pd.DataFrame) -> int:
    total = int(frame.index.memory_usage(deep=True))
    for _column_name, column in frame.items():
        if column.dtype == np.dtype(object):
            values = column.to_numpy(copy=False)
            if not values.flags.writeable:
                column = pd.Series(values.copy(), dtype=values.dtype, copy=False)
        total += int(column.memory_usage(index=False, deep=True))
    return total


def _memory_safe_kernel_threads(
    panel_row_count: int,
    requested_threads: int,
    *,
    panel_frame: pd.DataFrame | None = None,
    stock_count: int | None = None,
    max_partitions: int | None = None,
    scratch_bytes_per_row: int = 0,
) -> tuple[int, str | None]:
    """Limit in-process workers when panel scratch buffers may exhaust RAM."""
    requested = max(1, int(requested_threads))
    if requested <= 1:
        return requested, None
    try:
        import psutil

        available = int(psutil.virtual_memory().available)
    except Exception:
        return 1, "无法读取可用内存，已关闭 panel 并行分区"

    if panel_frame is None:
        if int(panel_row_count) < _PARALLEL_MEMORY_GUARD_ROWS:
            return requested, None
        parent_reserve = _PARALLEL_PARENT_MEMORY_RESERVE
        worker_reserve = _PARALLEL_WORKER_MEMORY_RESERVE // 4
        safe = min(requested, (available - parent_reserve) // worker_reserve)
    else:
        try:
            panel_bytes = max(0, _panel_frame_memory_bytes(panel_frame))
        except Exception:
            return 1, "无法估算 panel 内存，已关闭 panel 并行分区"
        parent_reserve = (_PARALLEL_PARENT_MEMORY_RESERVE // 2) + panel_bytes
        units = max(1, int(stock_count or requested))
        configured_max = max(2, int(max_partitions or requested))
        safe = 1
        for candidate in range(requested, 1, -1):
            partition_count = max(1, min(candidate, units, configured_max))
            partition_bytes = (panel_bytes + partition_count - 1) // partition_count
            scratch_bytes = max(0, int(scratch_bytes_per_row)) * max(
                1,
                (int(panel_row_count) + partition_count - 1) // partition_count,
            )
            worker_reserve = max(256 * 1024**2, partition_bytes * 2 + scratch_bytes)
            required = parent_reserve + candidate * worker_reserve
            if available >= required:
                safe = candidate
                break

    if safe < 2:
        return 1, (
            "可用内存不足以安全启动 panel worker "
            f"(available_mb={available // 1024**2}, "
            f"required_parent_mb={parent_reserve // 1024**2})"
        )
    if safe < requested:
        return int(safe), (
            f"按可用内存将 panel worker 从 {requested} 限制为 {safe} "
            f"(available_mb={available // 1024**2}, "
            f"reserved_parent_mb={parent_reserve // 1024**2})"
        )
    return requested, None


@dataclass(frozen=True, slots=True)
class ParallelExecutionPlan:
    """One deterministic worker decision for a panel execution wave."""

    requested_workers: int
    actual_workers: int
    cpu_tokens: int
    scratch_bytes: int
    additional_cpu_tokens: int = 0
    additional_memory_bytes: int = 0
    reason: str | None = None


def _requested_worker_count(value: object) -> tuple[int, bool]:
    """Resolve an integer or the explicit ``auto`` scheduler request."""

    if isinstance(value, str) and value.strip().casefold() == "auto":
        return max(1, os.cpu_count() or 1), True
    try:
        return resolve_worker_count(int(value), default=1), False
    except (TypeError, ValueError) as exc:
        raise ConfigurationError(
            f"performance.kernel_threads must be an integer, -1, or auto: {value!r}"
        ) from exc


def _parallel_worker_scratch_bytes(
    *,
    panel_bytes: int,
    row_count: int,
    partition_count: int,
    scratch_bytes_per_row: int,
) -> int:
    partition_rows = max(
        1,
        (int(row_count) + int(partition_count) - 1) // int(partition_count),
    )
    partition_bytes = max(
        0,
        (int(panel_bytes) + int(partition_count) - 1) // int(partition_count),
    )
    declared_scratch = max(0, int(scratch_bytes_per_row)) * partition_rows
    return max(256 * 1024**2, partition_bytes * 2 + declared_scratch)


def _runtime_resource_handles(runtime_resources):
    if runtime_resources is None:
        return None, None
    host = getattr(runtime_resources, "host", None)
    budget = getattr(host, "resource_budget", None)
    reservation = getattr(runtime_resources, "reservation", None)
    if budget is None or reservation is None:
        return None, None
    return budget, reservation


def _resolve_parallel_execution_plan(
    requested_workers: object,
    *,
    panel_row_count: int,
    units: int,
    panel_frame: pd.DataFrame | None,
    max_partitions: int,
    scratch_bytes_per_row: int = 0,
    threshold: int = _LARGE_PANEL_ROW_THRESHOLD,
    runtime_resources=None,
    inner_threads: int = 1,
    observed_seconds: float | None = None,
) -> ParallelExecutionPlan:
    """Choose and account for one bounded panel worker wave.

    The returned plan does not mutate the host reservation.  Callers only
    commit it after they have established that at least one stage will use
    the wave.  This keeps a request's CPU and scratch accounting tied to real
    work while still allowing the scheduler to inspect the host's remaining
    budget before starting futures.
    """

    requested, auto_mode = _requested_worker_count(requested_workers)
    requested = max(1, min(requested, max(1, int(max_partitions))))
    units = max(1, int(units))
    threshold = max(0, int(threshold))
    inner = max(1, int(inner_threads))
    if requested <= 1:
        return ParallelExecutionPlan(requested, 1, inner, 0, reason="requested workers <= 1")
    if int(panel_row_count) < threshold:
        return ParallelExecutionPlan(
            requested,
            1,
            inner,
            0,
            reason=f"panel rows {panel_row_count} below threshold {threshold}",
        )
    if units <= 1:
        return ParallelExecutionPlan(requested, 1, inner, 0, reason="panel has one execution unit")
    if auto_mode and observed_seconds is not None and float(observed_seconds) < 0.05:
        return ParallelExecutionPlan(
            requested,
            1,
            inner,
            0,
            reason="auto scheduler kept a low-cost wave serial",
        )
    from .engine_batch_parallel_common import resolve_parallel_execution_plan

    return resolve_parallel_execution_plan(
        requested,
        panel_row_count=panel_row_count,
        units=units,
        panel_frame=panel_frame,
        max_partitions=max_partitions,
        scratch_bytes_per_row=scratch_bytes_per_row,
        runtime_resources=runtime_resources,
        inner=inner,
    )


def _reserve_parallel_execution_plan(plan: ParallelExecutionPlan, runtime_resources) -> None:
    if runtime_resources is None or plan.actual_workers <= 1:
        return
    reservation = getattr(runtime_resources, "reservation", None)
    if reservation is None:
        return
    reservation.expand(
        memory_bytes=plan.additional_memory_bytes,
        cpu_tokens=plan.additional_cpu_tokens,
    )


def _check_partition_safety(descriptor, spec) -> tuple[bool, str | None]:
    """Check whether a strategy feature stage can use complete stock ranges."""
    feature_scope = str(getattr(spec, "feature_scope", "stock") or "stock").strip().casefold()
    if feature_scope != "stock":
        return False, "strategy feature_scope is not stock-local"
    strategy = getattr(descriptor, "strategy", None)
    if strategy is None:
        return False, "strategy descriptor does not own a strategy instance"
    try:
        instance_state = vars(strategy)
    except TypeError:
        instance_state = {}
    if instance_state:
        return False, "strategy instance carries mutable runtime state"
    from strategies.base import BaseStrategy

    reset_impl = getattr(type(strategy), "reset_runtime_state", None)
    if reset_impl is not BaseStrategy.reset_runtime_state:
        return False, "strategy defines a custom runtime-state lifecycle"
    plan = getattr(descriptor, "plan", None)
    if not bool(
        getattr(
            plan,
            "stock_partition_safe",
            getattr(plan, "parallel_feature_safe", False),
        )
    ):
        return False, (
            "strategy plan has no safe stock feature stage "
            "(no explicit pure stock feature kernel or legacy stock contract)"
        )
    return True, None


def _should_use_parallel_partitioning(
    panel_row_count: int,
    kernel_threads: int,
    descriptor,
    spec,
    *,
    cfg,
) -> tuple[bool, str | None]:
    threshold = int(
        getattr(
            cfg.performance,
            "parallel_partition_threshold",
            _LARGE_PANEL_ROW_THRESHOLD,
        )
    )
    if threshold < 0:
        raise ConfigurationError("parallel_partition_threshold must be >= 0")
    effective_threads = resolve_worker_count(kernel_threads, default=1)
    if effective_threads <= 1:
        return False, "kernel_threads <= 1"
    if panel_row_count < threshold:
        return False, f"panel rows {panel_row_count} below threshold {threshold}"
    return _check_partition_safety(descriptor, spec)


def _resolve_partition_count(kernel_threads: int, unique_dates: int, *, cfg) -> int:
    effective_threads = resolve_worker_count(kernel_threads, default=1)
    if effective_threads <= 1 or int(unique_dates) <= 1:
        return 1
    partition_count = min(effective_threads, unique_dates)
    max_partitions = int(getattr(cfg.performance, "parallel_partition_max", _MAX_PARTITIONS))
    if max_partitions < 2:
        raise ConfigurationError("parallel_partition_max must be >= 2")
    return max(2, min(partition_count, max_partitions))


def _partition_panel_by_stock_ranges(
    panel: PricePanel,
    n_partitions: int,
) -> list[tuple[int, int, int, int]]:
    """Split a sealed panel into deterministic complete stock ranges."""
    row_count = int(panel.row_count)
    if row_count == 0 or n_partitions <= 1:
        return [(0, row_count, 0, len(panel.index.stock_codes))]
    stock_offsets = np.asarray(panel.index.stock_offsets, dtype=np.int64)
    stock_count = len(panel.index.stock_codes)
    actual_partitions = min(int(n_partitions), stock_count)
    if actual_partitions <= 1:
        return [(0, row_count, 0, stock_count)]
    boundaries = [0]
    for partition_index in range(1, actual_partitions):
        target_row = row_count * partition_index / actual_partitions
        candidate = int(np.searchsorted(stock_offsets, target_row, side="left"))
        lower = boundaries[-1] + 1
        upper = stock_count - (actual_partitions - partition_index)
        boundaries.append(max(lower, min(candidate, upper)))
    boundaries.append(stock_count)
    return [
        (
            int(stock_offsets[boundaries[index]]),
            int(stock_offsets[boundaries[index + 1]]),
            int(boundaries[index]),
            int(boundaries[index + 1]),
        )
        for index in range(actual_partitions)
    ]


def _execute_stock_feature_partition(
    task: tuple[int, int, int, int, PricePanel, object, object, object],
) -> tuple[int, int, dict[str, np.ndarray]]:
    if len(task) != 8:
        raise DataValidationError("invalid stock feature task payload")
    start, stop, stock_start, stock_stop, panel, descriptor, strategy, task_spec = task
    if not isinstance(panel, PricePanel):
        raise DataValidationError("stock feature task requires a sealed PricePanel")
    from backtest.engines.decision_program_executor import DecisionProgramExecutor

    partition_panel = panel.stock_range(stock_start, stock_stop)
    if partition_panel.row_count != int(stop) - int(start):
        raise DataValidationError("stock feature task row range does not match panel view")
    store = DecisionProgramExecutor(
        descriptor=descriptor,
        strategy=strategy,
        spec=task_spec,
        profile_timing=False,
        timings={},
    ).compute_features(partition_panel)
    return int(start), int(stop), {
        name: np.asarray(store.columns[name])
        for name in store.names
    }


def _merge_stock_feature_partition_results(
    panel: PricePanel,
    partition_results: list[tuple[int, int, dict[str, np.ndarray]]],
) -> ColumnStore:
    if not partition_results:
        raise DataValidationError("parallel feature execution returned no partitions")
    ordered = sorted(partition_results, key=lambda item: item[0])
    expected_start = 0
    first_names = tuple(ordered[0][2])
    for index, (start, stop, columns) in enumerate(ordered):
        start, stop = int(start), int(stop)
        if start != expected_start or stop < start:
            raise DataValidationError(
                "parallel feature partitions do not cover a contiguous row space: "
                f"partition={index} start={start} expected={expected_start} stop={stop}"
            )
        if tuple(columns) != first_names:
            raise DataValidationError(
                "parallel feature partitions returned different columns: "
                f"partition={index} expected={first_names} got={tuple(columns)}"
            )
        expected_rows = stop - start
        for name in first_names:
            values = np.asarray(columns[name])
            if values.ndim != 1 or len(values) != expected_rows:
                raise DataValidationError(
                    f"parallel feature {name!r} has invalid partition length: "
                    f"expected={expected_rows} got={values.shape}"
                )
        expected_start = stop
    if expected_start != panel.row_count:
        raise DataValidationError(
            "parallel feature partitions do not cover the full panel: "
            f"covered={expected_start} rows={panel.row_count}"
        )
    expected_dtypes = {
        name: np.asarray(ordered[0][2][name]).dtype
        for name in first_names
    }
    merged_arrays = {
        name: np.empty(panel.row_count, dtype=expected_dtypes[name])
        for name in first_names
    }
    for start, stop, columns in ordered:
        for name in first_names:
            values = np.asarray(columns[name])
            if values.dtype != expected_dtypes[name]:
                raise DataValidationError(
                    f"parallel feature {name!r} changed dtype across partitions: "
                    f"expected={expected_dtypes[name]} got={values.dtype}"
                )
            merged_arrays[name][int(start) : int(stop)] = values
    merged_store = ColumnStore(panel)
    for name, values in merged_arrays.items():
        merged_store.register(name, values, owner="parallel_panel")
    return merged_store


def _execute_stock_feature_partitions(
    *,
    panel: PricePanel,
    descriptor,
    strategy,
    spec,
    worker_count: int,
    executor,
) -> ColumnStore:
    """Run stock-local feature partitions through the public facade seam."""

    engine_batch_facade = import_module("backtest.engine_batch")
    partitions = _partition_panel_by_stock_ranges(panel, n_partitions=worker_count)
    tasks = [
        (
            start,
            stop,
            stock_start,
            stock_stop,
            panel,
            descriptor,
            strategy,
            spec,
        )
        for start, stop, stock_start, stock_stop in partitions
    ]
    futures = [
        executor.submit(
            engine_batch_facade._execute_stock_feature_partition,
            task,
        )
        for task in tasks
    ]
    return _merge_stock_feature_partition_results(
        panel,
        [future.result() for future in futures],
    )


__all__ = [
    "_LARGE_PANEL_ROW_THRESHOLD",
    "_MAX_PARTITIONS",
    "_check_partition_safety",
    "_execute_stock_feature_partition",
    "_execute_stock_feature_partitions",
    "_memory_safe_kernel_threads",
    "_merge_stock_feature_partition_results",
    "_partition_panel_by_stock_ranges",
    "_reserve_parallel_execution_plan",
    "_resolve_partition_count",
    "_resolve_parallel_execution_plan",
    "_should_use_parallel_partitioning",
    "ParallelExecutionPlan",
]
