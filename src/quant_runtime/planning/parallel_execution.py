"""Bounded stock/date partitions for shared feature kernels.

Only explicitly safe kernels are partitioned. Stock slices retain complete
histories; temporal date kernels supply a two-stage parallel builder instead
of restarting compensated rolling state at a partition boundary.
"""

from __future__ import annotations

from concurrent.futures import Executor, wait
from time import perf_counter
from types import SimpleNamespace
from typing import Mapping

import numpy as np

from ..exceptions import ExecutionError
from ..features.kernels import execute_standard_kernel

STOCK_OPERATIONS = frozenset(
    {
        "shift",
        "lag",
        "diff",
        "pct_change",
        "return",
        "ewm_mean",
        "rolling_mean",
        "mean",
        "rolling_std",
        "std",
        "rolling_sum",
        "sum",
        "rolling_min",
        "min",
        "rolling_max",
        "max",
    }
)


def parallel_eligible(node) -> bool:
    if not node.pure or not node.deterministic or node.row_space != "panel":
        return False
    kernel = node.custom_kernel
    if kernel is None:
        return node.scope == "stock" and node.operation_id in STOCK_OPERATIONS
    if not bool(getattr(kernel, "parallel_safe", False)) or not bool(getattr(kernel, "deterministic", False)):
        return False
    if not callable(getattr(kernel, "execute_batch", None)):
        return False
    if node.scope == "stock":
        return str(getattr(kernel, "scope", "")) == "stock" and bool(getattr(kernel, "partition_output_dtype", ""))
    return node.scope == "date" and (
        callable(getattr(kernel, "parallel_builder", None))
        or (
            bool(getattr(kernel, "partition_output_dtype", ""))
            and int(getattr(kernel, "halo", 0)) == 0
            and node.lookback == 0
            and node.warmup == 0
        )
    )


def _boundaries(offsets: np.ndarray, workers: int) -> tuple[int, ...]:
    units = len(offsets) - 1
    actual = min(max(1, int(workers)), units)
    boundaries = [0]
    for part in range(1, actual):
        target = int(offsets[-1]) * part / actual
        position = int(np.searchsorted(offsets, target, side="left"))
        boundaries.append(max(boundaries[-1] + 1, min(position, units - actual + part)))
    return (*boundaries, units)


def _stock_partition_space(parent, first: int, stop: int, start: int, end: int):
    """Build only the compact indexes required by a stock-local kernel."""
    ids = np.asarray(parent.asset_id_by_row[start:end]) - first
    offsets = np.asarray(parent.asset_offsets[first : stop + 1]) - start
    ids.setflags(write=False)
    offsets.setflags(write=False)
    return SimpleNamespace(
        n_rows=end - start,
        n_assets=stop - first,
        n_dates=parent.n_dates,
        stock_codes=parent.stock_codes[first:stop],
        trade_dates=parent.trade_dates,
        asset_id_by_row=ids,
        asset_offsets=offsets,
        date_id_by_row=parent.date_id_by_row[start:end],
        eligibility_mask=None if parent.eligibility_mask is None else parent.eligibility_mask[start:end],
        universe_mask=parent.universe_mask[start:end],
    )


class ParallelFeatureExecutor:
    """One worker axis and stage telemetry owned by a feature-plan execution."""

    def __init__(self, executor: Executor | None, workers: int) -> None:
        self.executor = executor
        self.workers = max(1, int(workers))
        self.diagnostics: dict[str, float | int] = {
            "parallel_stock_batches": 0,
            "parallel_stock_tasks": 0,
            "parallel_date_batches": 0,
            "parallel_date_tasks": 0,
            "parallel_stock_sec": 0.0,
            "parallel_date_sec": 0.0,
        }

    def execute(self, node, values: Mapping[str, np.ndarray], row_space) -> tuple[object, bool]:
        kernel = node.custom_kernel
        if self.executor is None or self.workers <= 1 or not parallel_eligible(node):
            return self._serial(node, values, row_space), False
        if node.scope == "stock" and len(row_space.asset_offsets) > 2:
            return self._stock(node, values, row_space), True
        if node.scope == "date" and row_space.n_dates > 1:
            return self._date(node, values, row_space), not callable(getattr(kernel, "parallel_builder", None))
        return self._serial(node, values, row_space), False

    @staticmethod
    def _serial(node, values, row_space):
        if node.custom_kernel is not None:
            return node.custom_kernel.execute_batch(values, row_space)
        return execute_standard_kernel(node.operation_id, values, params=node.params, row_space=row_space)

    def _stock(self, node, values, row_space):
        started = perf_counter()
        boundaries = _boundaries(row_space.asset_offsets, self.workers)
        names = tuple(getattr(node.custom_kernel, "output_names", (node.output.name,)))
        dtype = node.custom_kernel.partition_output_dtype if node.custom_kernel is not None else node.output_dtype
        outputs = {name: np.empty(row_space.n_rows, dtype=dtype) for name in names}

        def compute(first, stop):
            start, end = int(row_space.asset_offsets[first]), int(row_space.asset_offsets[stop])
            space = _stock_partition_space(row_space, first, stop, start, end)
            inputs = {name: array[start:end] for name, array in values.items()}
            result = self._serial(node, inputs, space)
            columns = result if isinstance(result, Mapping) else {node.output.name: result}
            self._write(outputs, columns, slice(start, end), end - start)

        self._submit(compute, tuple(zip(boundaries[:-1], boundaries[1:], strict=True)))
        self.diagnostics["parallel_stock_batches"] += 1
        self.diagnostics["parallel_stock_tasks"] += len(boundaries) - 1
        self.diagnostics["parallel_stock_sec"] += perf_counter() - started
        for array in outputs.values():
            array.setflags(write=False)
        return outputs if node.custom_kernel is not None else outputs[node.output.name]

    def _date(self, node, values, row_space):
        started = perf_counter()
        kernel = node.custom_kernel
        if callable(getattr(kernel, "parallel_builder", None)):
            result = kernel.execute_parallel_batch(
                values, row_space, executor=self.executor, workers=self.workers, diagnostics=self.diagnostics
            )
        else:
            boundaries = _boundaries(row_space.date_offsets, self.workers)
            outputs = {
                name: np.empty(row_space.n_rows, dtype=kernel.partition_output_dtype) for name in kernel.output_names
            }

            def compute(first, stop):
                rows = row_space.rows_by_date[int(row_space.date_offsets[first]) : int(row_space.date_offsets[stop])]
                inputs = {name: array[rows] for name, array in values.items()}
                eligibility = None if row_space.eligibility_mask is None else row_space.eligibility_mask[rows]
                universe = row_space.universe_mask[rows]
                universe.setflags(write=False)
                if eligibility is not None:
                    eligibility.setflags(write=False)
                space = SimpleNamespace(
                    n_rows=len(rows),
                    date_id_by_row=row_space.date_id_by_row[rows],
                    eligibility_mask=eligibility,
                    universe_mask=universe,
                )
                result = kernel.execute_batch(inputs, space)
                self._write(outputs, result, rows, len(rows))

            self._submit(compute, tuple(zip(boundaries[:-1], boundaries[1:], strict=True)))
            self.diagnostics["parallel_date_tasks"] += len(boundaries) - 1
            for array in outputs.values():
                array.setflags(write=False)
            result = outputs
        self.diagnostics["parallel_date_batches"] += 1
        self.diagnostics["parallel_date_sec"] += perf_counter() - started
        return result

    @staticmethod
    def _write(outputs, columns, rows, length):
        if tuple(columns) != tuple(outputs):
            raise ExecutionError("partitioned kernel returned unexpected output columns")
        for name, destination in outputs.items():
            source = np.asarray(columns[name])
            if source.ndim != 1 or len(source) != length:
                raise ExecutionError(f"partitioned output {name!r} is not row aligned")
            destination[rows] = source

    def _submit(self, function, arguments):
        futures = [self.executor.submit(function, *args) for args in arguments]
        wait(futures)
        for future in futures:
            future.result()
