"""Stock-local feature partitioning, execution, and positional merging."""
from __future__ import annotations

import numpy as np

from backtest.panel_native import ColumnStore, PricePanel
from core import resolve_worker_count
from core.exceptions import ConfigurationError, DataValidationError

from .engine_batch_parallel_common import _LARGE_PANEL_ROW_THRESHOLD, _MAX_PARTITIONS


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
    """Run stock-local feature partitions on the shared executor."""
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
            _execute_stock_feature_partition,
            task,
        )
        for task in tasks
    ]
    return _merge_stock_feature_partition_results(
        panel,
        [future.result() for future in futures],
    )


__all__ = [
    "_check_partition_safety",
    "_execute_stock_feature_partition",
    "_execute_stock_feature_partitions",
    "_merge_stock_feature_partition_results",
    "_partition_panel_by_stock_ranges",
    "_resolve_partition_count",
    "_should_use_parallel_partitioning",
]
