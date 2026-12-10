"""Small deterministic feature kernels and typed batch-kernel adapters."""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass

import numpy as np

from core.numerics.array_ops import rolling_by_offsets, shift_by_offsets

from ..exceptions import ContractError


@dataclass(frozen=True, slots=True)
class ArrayBatchKernel:
    """Typed multi-output kernel evaluated once per compiled-plan execution."""

    kernel_id: str
    inputs: tuple[object, ...]
    output_names: tuple[str, ...]
    executor: Callable[[Mapping[str, np.ndarray], object], Mapping[str, object]]
    source_hash: str = ""

    def __post_init__(self) -> None:
        kernel_id = str(self.kernel_id or "").strip()
        inputs = tuple(self.inputs)
        outputs = tuple(str(name).strip() for name in self.output_names if str(name).strip())
        if not kernel_id or not outputs or len(set(outputs)) != len(outputs):
            raise ContractError("array batch kernel id and unique outputs are required")
        if not callable(self.executor):
            raise ContractError("array batch kernel executor must be callable")
        source_hash = str(self.source_hash or "").strip()
        if not source_hash:
            source_hash = hashlib.sha256(
                repr((kernel_id, outputs, getattr(self.executor, "__code__", None))).encode("utf-8")
            ).hexdigest()
        object.__setattr__(self, "kernel_id", kernel_id)
        object.__setattr__(self, "inputs", inputs)
        object.__setattr__(self, "output_names", outputs)
        object.__setattr__(self, "source_hash", source_hash)

    def execute_batch(self, values: Mapping[str, np.ndarray], row_space: object) -> Mapping[str, object]:
        built = self.executor(values, row_space)
        if not isinstance(built, Mapping):
            raise ContractError(f"array batch kernel {self.kernel_id} must return a mapping")
        names = tuple(str(name) for name in built)
        if names != self.output_names:
            raise ContractError(
                f"array batch kernel {self.kernel_id} returned columns {names}; expected {self.output_names}"
            )
        return built


class ArrayPanelView:
    """Minimal read-only panel view used by loading-boundary kernel adapters."""

    __slots__ = ("_values", "_row_space")

    def __init__(self, values: Mapping[str, np.ndarray], row_space: object) -> None:
        self._values = values
        self._row_space = row_space

    @property
    def row_count(self) -> int:
        return int(getattr(self._row_space, "n_rows"))

    @property
    def stock_id_by_row(self) -> np.ndarray:
        return np.asarray(getattr(self._row_space, "asset_id_by_row"))

    @property
    def date_id_by_row(self) -> np.ndarray:
        return np.asarray(getattr(self._row_space, "date_id_by_row"))

    @property
    def column_names(self) -> tuple[str, ...]:
        return tuple(str(name) for name in self._values)

    @property
    def universe_eligible(self) -> np.ndarray | None:
        value = getattr(self._row_space, "eligibility_mask", None)
        if value is None:
            value = getattr(self._row_space, "universe_mask", None)
        return None if value is None else np.asarray(value)

    def column(self, name: str) -> np.ndarray:
        try:
            return np.asarray(self._values[name])
        except KeyError as exc:
            raise ContractError(f"array panel view is missing column {name!r}") from exc

    def stock_slice(self, stock_id: int) -> slice:
        offsets = np.asarray(getattr(self._row_space, "asset_offsets"))
        if stock_id < 0 or stock_id + 1 >= len(offsets):
            raise IndexError(f"stock_id out of range: {stock_id}")
        return slice(int(offsets[stock_id]), int(offsets[stock_id + 1]))

    def date_rows(self, date_id: int) -> np.ndarray:
        offsets = np.asarray(getattr(self._row_space, "date_offsets"))
        rows = np.asarray(getattr(self._row_space, "rows_by_date"))
        if date_id < 0 or date_id + 1 >= len(offsets):
            raise IndexError(f"date_id out of range: {date_id}")
        return rows[int(offsets[date_id]) : int(offsets[date_id + 1])]


def _one_input(values: Mapping[str, np.ndarray]) -> np.ndarray:
    if len(values) != 1:
        raise ContractError("unary feature operation expects one input")
    return np.asarray(next(iter(values.values())))


def _two_inputs(values: Mapping[str, np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
    if len(values) != 2:
        raise ContractError("binary feature operation expects two inputs")
    first, second = values.values()
    return np.asarray(first), np.asarray(second)


def _shift(values: np.ndarray, periods: int, row_space: object) -> np.ndarray:
    if periods < 0:
        raise ContractError("negative shift is not a causal feature operation")
    return shift_by_offsets(values, row_space.asset_offsets, periods)


def _rolling(values: np.ndarray, window: int, min_periods: int, row_space: object, *, mode: int) -> np.ndarray:
    if window <= 0 or min_periods <= 0 or min_periods > window:
        raise ContractError("rolling window/min_periods are invalid")
    return rolling_by_offsets(np.asarray(values, dtype=float), row_space.asset_offsets, window, min_periods, mode)


def _ewm_mean(values: np.ndarray, span: int, row_space: object) -> np.ndarray:
    if span <= 0:
        raise ContractError("ewm span must be positive")
    alpha = 2.0 / (float(span) + 1.0)
    numeric = np.asarray(values, dtype=float)
    output = np.full(len(numeric), np.nan, dtype=float)
    offsets = np.asarray(row_space.asset_offsets, dtype=np.int64)
    for start, end in zip(offsets[:-1], offsets[1:], strict=True):
        previous = np.nan
        for row in range(int(start), int(end)):
            current = numeric[row]
            if not np.isfinite(current):
                previous = np.nan
                continue
            previous = current if not np.isfinite(previous) else alpha * current + (1.0 - alpha) * previous
            output[row] = previous
    return output


def execute_standard_kernel(
    operation_id: str, values: Mapping[str, np.ndarray], *, params: Mapping[str, object], row_space: object
) -> np.ndarray:
    operation = str(operation_id).casefold()
    if operation == "identity":
        return np.array(_one_input(values), dtype=float, copy=True)
    if operation in {"add", "subtract", "multiply", "divide"}:
        first, second = _two_inputs(values)
        with np.errstate(divide="ignore", invalid="ignore"):
            if operation == "add":
                result = first + second
            elif operation == "subtract":
                result = first - second
            elif operation == "multiply":
                result = first * second
            else:
                result = np.divide(first, second, out=np.full(len(first), np.nan, dtype=float), where=second != 0)
        return np.asarray(result, dtype=float)
    if operation == "diff":
        periods = int(params.get("periods", params.get("lag", 1)))
        if periods <= 0:
            raise ContractError("diff periods must be positive")
        current = _one_input(values).astype(float, copy=False)
        previous = _shift(current, periods, row_space)
        return current - previous
    if operation == "clip":
        source = _one_input(values).astype(float, copy=False)
        lower = params.get("a_min")
        upper = params.get("a_max")
        result = np.array(source, copy=True)
        finite = np.isfinite(source)
        if lower is not None:
            result[finite] = np.maximum(result[finite], float(lower))
        if upper is not None:
            result[finite] = np.minimum(result[finite], float(upper))
        return result
    if operation == "abs":
        return np.abs(_one_input(values).astype(float, copy=False))
    if operation == "divide_safe":
        first, second = _two_inputs(values)
        fill_value = float(params.get("fill_value", np.nan))
        result = np.full(len(first), fill_value, dtype=float)
        valid = np.isfinite(first) & np.isfinite(second) & (second != 0)
        with np.errstate(divide="ignore", invalid="ignore"):
            result[valid] = first[valid] / second[valid]
        return result
    if operation in {"add_scalar", "subtract_scalar", "subtract_from_scalar", "multiply_scalar", "divide_scalar"}:
        source = _one_input(values).astype(float, copy=False)
        scalar = float(params.get("scalar", 0.0))
        if operation == "add_scalar":
            return source + scalar
        if operation == "subtract_scalar":
            return source - scalar
        if operation == "subtract_from_scalar":
            return scalar - source
        if operation == "multiply_scalar":
            return source * scalar
        with np.errstate(divide="ignore", invalid="ignore"):
            return np.divide(source, scalar, out=np.full(len(source), np.nan), where=scalar != 0)
    if operation == "greater_than_scalar":
        source = _one_input(values).astype(float, copy=False)
        result = np.full(len(source), np.nan, dtype=float)
        valid = np.isfinite(source)
        result[valid] = (source[valid] > float(params.get("threshold", 0.0))).astype(float)
        return result
    if operation == "cast_to_float":
        return _one_input(values).astype(float, copy=False)
    if operation == "ewm_mean":
        return _ewm_mean(_one_input(values), int(params.get("span", 1)), row_space)
    if operation in {"shift", "lag"}:
        return _shift(_one_input(values), int(params.get("periods", params.get("lag", 1))), row_space)
    if operation in {"rolling_mean", "mean"}:
        window = int(params.get("window", 1))
        min_periods = int(params.get("min_periods", window))
        return _rolling(_one_input(values), window, min_periods, row_space, mode=0)
    if operation in {"rolling_std", "std"}:
        window = int(params.get("window", 1))
        min_periods = int(params.get("min_periods", window))
        return _rolling(_one_input(values), window, min_periods, row_space, mode=1)
    if operation in {"rolling_max", "max"}:
        window = int(params.get("window", 1))
        min_periods = int(params.get("min_periods", window))
        return _rolling(_one_input(values), window, min_periods, row_space, mode=4)
    if operation in {"pct_change", "return"}:
        periods = int(params.get("periods", params.get("window", 1)))
        if periods <= 0:
            raise ContractError("pct_change periods must be positive")
        previous = _shift(_one_input(values), periods, row_space)
        current = np.asarray(_one_input(values), dtype=float)
        with np.errstate(divide="ignore", invalid="ignore"):
            return (
                np.divide(current, previous, out=np.full(len(current), np.nan, dtype=float), where=previous != 0) - 1.0
            )
    if operation == "log":
        value = np.asarray(_one_input(values), dtype=float)
        with np.errstate(invalid="ignore", divide="ignore"):
            return np.log(value)
    raise ContractError(f"unsupported feature operation: {operation_id}")


SUPPORTED_STANDARD_OPERATIONS = frozenset(
    {
        "identity",
        "add",
        "subtract",
        "multiply",
        "divide",
        "diff",
        "clip",
        "abs",
        "divide_safe",
        "add_scalar",
        "subtract_scalar",
        "subtract_from_scalar",
        "multiply_scalar",
        "divide_scalar",
        "greater_than_scalar",
        "cast_to_float",
        "ewm_mean",
        "shift",
        "lag",
        "rolling_mean",
        "mean",
        "rolling_std",
        "std",
        "rolling_max",
        "max",
        "pct_change",
        "return",
        "log",
    }
)

__all__ = ["ArrayBatchKernel", "ArrayPanelView", "SUPPORTED_STANDARD_OPERATIONS", "execute_standard_kernel"]
