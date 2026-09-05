"""Optional Numba-backed kernels exposed through the stable strategy API."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
from threading import Lock

import numpy as np

from core.panel_contracts import FeatureBatch
from core.panel_native import PanelView


_NUMBA_LOCK = Lock()
_NUMBA_FUNCTIONS: tuple[object, object] | None = None
_UNARY_OPERATION_CODES = {
    "shift": 0,
    "pct_change": 1,
    "rolling_mean": 2,
    "rolling_std": 3,
}
_BINARY_OPERATION_CODES = {
    "add": 0,
    "subtract": 1,
    "multiply": 2,
    "divide": 3,
}


def _build_numba_unary():
    from numba import njit

    @njit(nogil=True, cache=False)
    def unary(values, stock_ids, operation, periods, window, min_periods):
        output = np.full(values.shape[0], np.nan, dtype=np.float64)
        for row in range(values.shape[0]):
            source = row - periods
            if operation == 0:
                if source >= 0 and stock_ids[source] == stock_ids[row]:
                    output[row] = values[source]
            elif operation == 1:
                if source >= 0 and stock_ids[source] == stock_ids[row] and values[source] != 0.0:
                    output[row] = values[row] / values[source] - 1.0
            else:
                left = max(0, row - window + 1)
                count = 0
                total = 0.0
                total_square = 0.0
                for source in range(left, row + 1):
                    if stock_ids[source] != stock_ids[row]:
                        continue
                    value = values[source]
                    if not np.isfinite(value):
                        continue
                    count += 1
                    total += value
                    total_square += value * value
                if count >= min_periods:
                    mean = total / count
                    if operation == 2:
                        output[row] = mean
                    elif count > 1:
                        variance = (total_square - count * mean * mean) / (count - 1)
                        output[row] = math.sqrt(max(0.0, variance))
        return output

    return unary


def _build_numba_binary():
    from numba import njit

    @njit(nogil=True, cache=False)
    def binary(first, second, operation):
        output = np.full(first.shape[0], np.nan, dtype=np.float64)
        for row in range(first.shape[0]):
            left = first[row]
            right = second[row]
            if operation == 0:
                output[row] = left + right
            elif operation == 1:
                output[row] = left - right
            elif operation == 2:
                output[row] = left * right
            elif right != 0.0:
                output[row] = left / right
        return output

    return binary


def _numba_functions() -> tuple[object, object] | None:
    """Build the nopython kernels lazily so ordinary V1 imports stay light."""
    global _NUMBA_FUNCTIONS
    if _NUMBA_FUNCTIONS is not None:
        return _NUMBA_FUNCTIONS
    with _NUMBA_LOCK:
        if _NUMBA_FUNCTIONS is None:
            try:
                _NUMBA_FUNCTIONS = (_build_numba_unary(), _build_numba_binary())
            except Exception:
                return None
    return _NUMBA_FUNCTIONS


def _implementation_hash(*parts: object) -> str:
    return hashlib.sha256(repr(tuple(parts)).encode("utf-8")).hexdigest()


def _stock_boundaries(stock_ids: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    if len(stock_ids) == 0:
        return np.empty(0, dtype=np.int64), np.empty(0, dtype=np.int64)
    changes = np.flatnonzero(stock_ids[1:] != stock_ids[:-1]) + 1
    starts = np.concatenate((np.asarray([0], dtype=np.int64), changes.astype(np.int64)))
    stops = np.concatenate((changes.astype(np.int64), np.asarray([len(stock_ids)], dtype=np.int64)))
    return starts, stops


def _date_groups(date_rows: np.ndarray, groups: np.ndarray | None) -> tuple[np.ndarray, ...]:
    if groups is None:
        return (date_rows,)
    values = groups[date_rows]
    return tuple(
        date_rows[values == group]
        for group in dict.fromkeys(values.tolist())
    )


def _rank_values(
    values: np.ndarray,
    *,
    ascending: bool,
    as_percent: bool,
) -> tuple[np.ndarray, np.ndarray]:
    order = np.argsort(values if ascending else -values, kind="stable")
    ordered = values[order]
    ranks = np.empty(len(order), dtype=np.float64)
    start = 0
    while start < len(order):
        stop = start + 1
        while stop < len(order) and ordered[stop] == ordered[start]:
            stop += 1
        ranks[start:stop] = (start + 1 + stop) / 2.0
        start = stop
    if as_percent:
        ranks /= len(order)
    return order, ranks


def _aggregate_value(values: np.ndarray, aggregation: str) -> float:
    if not len(values):
        return 0.0 if aggregation == "count" else math.nan
    if aggregation == "count":
        return float(len(values))
    if aggregation == "sum":
        return float(np.sum(values))
    if aggregation == "mean":
        return float(np.mean(values))
    if aggregation == "median":
        return float(np.median(values))
    if aggregation == "min":
        return float(np.min(values))
    if aggregation == "max":
        return float(np.max(values))
    return float(np.std(values, ddof=1)) if len(values) > 1 else math.nan


@dataclass(frozen=True, slots=True)
class StandardStockKernel:
    """GIL-free stock-local operator for a FeatureGraph node."""

    operation: str
    input_names: tuple[str, ...]
    output_name: str
    periods: int = 1
    window: int = 1
    min_periods: int | None = None
    kernel_id: str = ""
    scope: str = "stock"
    deterministic: bool = True
    parallel_safe: bool = True
    backend: str = "numba"

    def __post_init__(self) -> None:
        operation = str(self.operation or "").strip().casefold()
        input_names = tuple(str(name).strip() for name in self.input_names if str(name).strip())
        output_name = str(self.output_name or "").strip()
        unary_ops = {"shift", "pct_change", "rolling_mean", "rolling_std"}
        binary_ops = {"add", "subtract", "multiply", "divide"}
        if operation not in unary_ops | binary_ops:
            raise ValueError(f"unsupported standard stock operation: {operation!r}")
        expected_inputs = 1 if operation in unary_ops else 2
        if len(input_names) != expected_inputs or not output_name:
            raise ValueError("standard stock kernel input/output contract is invalid")
        if int(self.periods) < 0 or int(self.window) <= 0:
            raise ValueError("standard stock kernel periods/window are invalid")
        if operation == "pct_change" and int(self.periods) <= 0:
            raise ValueError("standard stock kernel pct_change periods must be positive")
        min_periods = self.window if self.min_periods is None else int(self.min_periods)
        if min_periods <= 0 or min_periods > int(self.window):
            raise ValueError("standard stock kernel min_periods is invalid")
        object.__setattr__(self, "operation", operation)
        object.__setattr__(self, "input_names", input_names)
        object.__setattr__(self, "output_name", output_name)
        object.__setattr__(self, "periods", int(self.periods))
        object.__setattr__(self, "window", int(self.window))
        object.__setattr__(self, "min_periods", min_periods)
        object.__setattr__(
            self,
            "kernel_id",
            str(self.kernel_id or f"standard_stock_{operation}_{output_name}").strip(),
        )

    @property
    def source_hash(self) -> str:
        return _implementation_hash(
            "standard-stock-kernel-v1",
            self.operation,
            self.input_names,
            self.output_name,
            self.periods,
            self.window,
            self.min_periods,
        )

    def _fallback(self, values: tuple[np.ndarray, ...], stock_ids: np.ndarray) -> np.ndarray:
        first = np.asarray(values[0], dtype=np.float64)
        output = np.full(len(first), np.nan, dtype=np.float64)
        starts, stops = _stock_boundaries(stock_ids)
        if self.operation == "shift":
            for start, stop in zip(starts, stops, strict=True):
                left, right = int(start), int(stop)
                if self.periods < right - left:
                    output[left + self.periods : right] = first[left : right - self.periods]
        elif self.operation == "pct_change":
            for start, stop in zip(starts, stops, strict=True):
                left, right = int(start), int(stop)
                if self.periods < right - left:
                    previous = first[left : right - self.periods]
                    current = first[left + self.periods : right]
                    with np.errstate(divide="ignore", invalid="ignore"):
                        output[left + self.periods : right] = np.divide(
                            current,
                            previous,
                            out=np.full(len(current), np.nan),
                            where=previous != 0,
                        ) - 1.0
        elif self.operation in {"add", "subtract", "multiply", "divide"}:
            second = np.asarray(values[1], dtype=np.float64)
            with np.errstate(divide="ignore", invalid="ignore"):
                if self.operation == "add":
                    output = first + second
                elif self.operation == "subtract":
                    output = first - second
                elif self.operation == "multiply":
                    output = first * second
                else:
                    output = np.divide(first, second, out=output, where=second != 0)
        else:
            for start, stop in zip(starts, stops, strict=True):
                left, right = int(start), int(stop)
                for row in range(left, right):
                    window = first[max(left, row - self.window + 1) : row + 1]
                    valid = window[np.isfinite(window)]
                    if len(valid) >= int(self.min_periods):
                        output[row] = (
                            float(np.mean(valid))
                            if self.operation == "rolling_mean"
                            else float(np.std(valid, ddof=1))
                        )
        return np.asarray(output, dtype=np.float64)

    def execute(self, panel: PanelView) -> FeatureBatch:
        values = tuple(np.asarray(panel.column(name), dtype=np.float64) for name in self.input_names)
        stock_ids = np.asarray(panel.stock_id_by_row, dtype=np.int64)
        functions = _numba_functions()
        output = (
            self._fallback(values, stock_ids)
            if functions is None
            else self._execute_numba(functions, values, stock_ids)
        )
        return FeatureBatch(columns={self.output_name: np.asarray(output, dtype=np.float64)})

    def _execute_numba(
        self,
        functions: tuple[object, object],
        values: tuple[np.ndarray, ...],
        stock_ids: np.ndarray,
    ) -> np.ndarray:
        unary_code = _UNARY_OPERATION_CODES.get(self.operation)
        if unary_code is not None:
            return functions[0](
                values[0],
                stock_ids,
                unary_code,
                self.periods,
                self.window,
                int(self.min_periods),
            )
        return functions[1](values[0], values[1], _BINARY_OPERATION_CODES[self.operation])


@dataclass(frozen=True, slots=True)
class StandardDateKernel:
    """Deterministic complete-date cross-sectional operator."""

    operation: str
    input_name: str
    output_name: str
    group_input_name: str | None = None
    ascending: bool = True
    aggregate: str = "mean"
    kernel_id: str = ""
    scope: str = "date"
    deterministic: bool = True
    parallel_safe: bool = True
    backend: str = "numpy"

    def __post_init__(self) -> None:
        operation = str(self.operation or "").strip().casefold()
        if operation not in {"rank", "pct_rank", "aggregate"}:
            raise ValueError(f"unsupported standard date operation: {operation!r}")
        aggregate = str(self.aggregate or "mean").strip().casefold()
        if operation == "aggregate" and aggregate not in {"mean", "sum", "median", "count", "min", "max", "std"}:
            raise ValueError(f"unsupported standard date aggregation: {aggregate!r}")
        object.__setattr__(self, "operation", operation)
        object.__setattr__(self, "input_name", str(self.input_name).strip())
        object.__setattr__(self, "output_name", str(self.output_name).strip())
        object.__setattr__(
            self,
            "group_input_name",
            str(self.group_input_name).strip() if self.group_input_name else None,
        )
        object.__setattr__(self, "aggregate", aggregate)
        object.__setattr__(self, "kernel_id", str(self.kernel_id or f"standard_date_{operation}_{self.output_name}").strip())

    @property
    def source_hash(self) -> str:
        return _implementation_hash(
            "standard-date-kernel-v1",
            self.operation,
            self.input_name,
            self.output_name,
            self.group_input_name,
            self.ascending,
            self.aggregate,
        )

    def execute(self, panel: PanelView) -> FeatureBatch:
        values = np.asarray(panel.column(self.input_name), dtype=np.float64)
        date_ids = np.asarray(panel.date_id_by_row, dtype=np.int64)
        groups = (
            np.asarray(panel.column(self.group_input_name))
            if self.group_input_name
            else None
        )
        output = np.full(panel.row_count, np.nan, dtype=np.float64)
        for date_id in np.unique(date_ids):
            date_rows = np.flatnonzero(date_ids == date_id)
            for rows in _date_groups(date_rows, groups):
                sample = values[rows]
                valid = np.isfinite(sample)
                valid_rows = rows[valid]
                valid_values = sample[valid]
                if self.operation in {"rank", "pct_rank"}:
                    if not len(valid_rows):
                        continue
                    order, ranks = _rank_values(
                        valid_values,
                        ascending=self.ascending,
                        as_percent=self.operation == "pct_rank",
                    )
                    output[valid_rows[order]] = ranks
                else:
                    output[rows] = _aggregate_value(valid_values, self.aggregate)
        return FeatureBatch(columns={self.output_name: output})


__all__ = ["StandardDateKernel", "StandardStockKernel"]
