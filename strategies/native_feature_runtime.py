"""Reusable array-native feature builders for stock-local strategy nodes."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
import hashlib
import inspect
import math
from threading import Lock
import numpy as np

from core.exceptions import DataValidationError
from core.panel_contracts import FeatureBatch
from core.panel_native import PanelView
from .feature_graph import FeatureGraph


_NUMBA_LOCK = Lock()
_NUMBA_OPS: tuple[object, ...] | None = None


def _build_numba_shift() -> object:
    from numba import njit

    @njit(nogil=True, cache=False)
    def shift(values, stock_ids, periods):
        output = np.full(values.shape[0], np.nan, dtype=np.float64)
        if periods < 0:
            return output
        for row in range(values.shape[0]):
            source = row - periods
            if source >= 0 and stock_ids[source] == stock_ids[row]:
                output[row] = values[source]
        return output
    return shift


def _build_numba_rolling() -> object:
    from numba import njit

    @njit(nogil=True, cache=False)
    def rolling(values, stock_ids, window, min_periods, mode):
        output = np.full(values.shape[0], np.nan, dtype=np.float64)
        for row in range(values.shape[0]):
            left = max(0, row - window + 1)
            count = 0
            total = 0.0
            total_square = 0.0
            minimum = math.inf
            maximum = -math.inf
            for source in range(left, row + 1):
                if stock_ids[source] != stock_ids[row]:
                    continue
                value = values[source]
                if not np.isfinite(value):
                    continue
                count += 1
                total += value
                total_square += value * value
                if value < minimum:
                    minimum = value
                if value > maximum:
                    maximum = value
            if count < min_periods:
                continue
            if mode == 0:
                output[row] = total / count
            elif mode == 1:
                if count > 1:
                    variance = (total_square - count * (total / count) ** 2) / (count - 1)
                    output[row] = math.sqrt(max(0.0, variance))
            elif mode == 2:
                output[row] = total
            elif mode == 3:
                output[row] = minimum
            else:
                output[row] = maximum
        return output
    return rolling


def _build_numba_ema() -> object:
    from numba import njit

    @njit(nogil=True, cache=False)
    def ema(values, stock_ids, span, min_periods):
        output = np.full(values.shape[0], np.nan, dtype=np.float64)
        alpha = 2.0 / (span + 1.0)
        previous_stock = -1
        previous = np.nan
        observed = 0
        for row in range(values.shape[0]):
            stock_id = stock_ids[row]
            if stock_id != previous_stock:
                previous_stock = stock_id
                previous = np.nan
                observed = 0
            value = values[row]
            if not np.isfinite(value):
                continue
            if np.isfinite(previous):
                previous = alpha * value + (1.0 - alpha) * previous
            else:
                previous = value
            observed += 1
            if observed >= min_periods:
                output[row] = previous
        return output
    return ema


def _build_numba_ops() -> tuple[object, ...]:
    return _build_numba_shift(), _build_numba_rolling(), _build_numba_ema()


def _numba_ops() -> tuple[object, ...] | None:
    global _NUMBA_OPS
    if _NUMBA_OPS is not None:
        return _NUMBA_OPS
    with _NUMBA_LOCK:
        if _NUMBA_OPS is None:
            try:
                _NUMBA_OPS = _build_numba_ops()
            except Exception:
                return None
    return _NUMBA_OPS


def _stock_boundaries(stock_ids: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    if len(stock_ids) == 0:
        return np.empty(0, dtype=np.int64), np.empty(0, dtype=np.int64)
    changes = np.flatnonzero(stock_ids[1:] != stock_ids[:-1]) + 1
    starts = np.concatenate((np.asarray([0], dtype=np.int64), changes.astype(np.int64)))
    stops = np.concatenate((changes.astype(np.int64), np.asarray([len(stock_ids)], dtype=np.int64)))
    return starts, stops


def _fallback_shift(values: np.ndarray, stock_ids: np.ndarray, periods: int) -> np.ndarray:
    output = np.full(len(values), np.nan, dtype=np.float64)
    starts, stops = _stock_boundaries(stock_ids)
    for start, stop in zip(starts, stops, strict=True):
        left, right = int(start), int(stop)
        if periods < right - left:
            output[left + periods : right] = values[left : right - periods]
    return output


def _fallback_rolling(
    values: np.ndarray,
    stock_ids: np.ndarray,
    window: int,
    min_periods: int,
    mode: int,
) -> np.ndarray:
    output = np.full(len(values), np.nan, dtype=np.float64)
    starts, stops = _stock_boundaries(stock_ids)
    for start, stop in zip(starts, stops, strict=True):
        left_stock, right_stock = int(start), int(stop)
        for row in range(left_stock, right_stock):
            sample = values[max(left_stock, row - window + 1) : row + 1]
            valid = sample[np.isfinite(sample)]
            if len(valid) < min_periods:
                continue
            if mode == 0:
                output[row] = float(np.mean(valid))
            elif mode == 1 and len(valid) > 1:
                output[row] = float(np.std(valid, ddof=1))
            elif mode == 2:
                output[row] = float(np.sum(valid))
            elif mode == 3:
                output[row] = float(np.min(valid))
            elif mode == 4:
                output[row] = float(np.max(valid))
    return output


def _array(values: object) -> np.ndarray:
    return np.asarray(values, dtype=np.float64)


def stock_shift(values: object, stock_ids: np.ndarray, periods: int = 1) -> np.ndarray:
    numeric = _array(values)
    functions = _numba_ops()
    if functions is not None:
        return np.asarray(functions[0](numeric, stock_ids, int(periods)), dtype=np.float64)
    return _fallback_shift(numeric, stock_ids, int(periods))


def stock_rolling(
    values: object,
    stock_ids: np.ndarray,
    window: int,
    *,
    min_periods: int | None = None,
    mode: str = "mean",
) -> np.ndarray:
    numeric = _array(values)
    window_int = int(window)
    minimum = window_int if min_periods is None else int(min_periods)
    if window_int <= 0 or minimum <= 0 or minimum > window_int:
        raise ValueError("rolling window/min_periods are invalid")
    mode_code = {"mean": 0, "std": 1, "sum": 2, "min": 3, "max": 4}.get(str(mode).casefold())
    if mode_code is None:
        raise ValueError(f"unsupported rolling mode: {mode!r}")
    functions = _numba_ops()
    if functions is not None:
        return np.asarray(
            functions[1](numeric, stock_ids, window_int, minimum, mode_code),
            dtype=np.float64,
        )
    return _fallback_rolling(numeric, stock_ids, window_int, minimum, mode_code)


def stock_ema(
    values: object,
    stock_ids: np.ndarray,
    span: int,
    *,
    min_periods: int | None = None,
) -> np.ndarray:
    numeric = _array(values)
    span_int = int(span)
    minimum = span_int if min_periods is None else int(min_periods)
    if span_int <= 0 or minimum <= 0:
        raise ValueError("EMA span/min_periods are invalid")
    functions = _numba_ops()
    if functions is not None:
        return np.asarray(functions[2](numeric, stock_ids, span_int, minimum), dtype=np.float64)
    output = np.full(len(numeric), np.nan, dtype=np.float64)
    starts, stops = _stock_boundaries(stock_ids)
    alpha = 2.0 / (span_int + 1.0)
    for start, stop in zip(starts, stops, strict=True):
        previous = math.nan
        observed = 0
        for row in range(int(start), int(stop)):
            value = numeric[row]
            if not np.isfinite(value):
                continue
            previous = value if not np.isfinite(previous) else alpha * value + (1.0 - alpha) * previous
            observed += 1
            if observed >= minimum:
                output[row] = previous
    return output


def stock_pct_change(values: object, stock_ids: np.ndarray, periods: int = 1) -> np.ndarray:
    current = _array(values)
    previous = stock_shift(current, stock_ids, periods)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.divide(
            current,
            previous,
            out=np.full(len(current), np.nan, dtype=np.float64),
            where=previous != 0,
        ) - 1.0


def stock_rsi(values: object, stock_ids: np.ndarray, window: int) -> np.ndarray:
    current = _array(values)
    delta = current - stock_shift(current, stock_ids, 1)
    gain = np.where(np.isfinite(delta), np.maximum(delta, 0.0), np.nan)
    loss = np.where(np.isfinite(delta), np.maximum(-delta, 0.0), np.nan)
    average_gain = stock_rolling(gain, stock_ids, window)
    average_loss = stock_rolling(loss, stock_ids, window)
    with np.errstate(divide="ignore", invalid="ignore"):
        relative = np.divide(
            average_gain,
            average_loss,
            out=np.full(len(current), np.nan, dtype=np.float64),
            where=average_loss != 0,
        )
        output = 100.0 - (100.0 / (1.0 + relative))
    return output


def safe_divide(numerator: object, denominator: object) -> np.ndarray:
    left, right = np.broadcast_arrays(_array(numerator), _array(denominator))
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.divide(
            left,
            right,
            out=np.full(left.shape, np.nan, dtype=np.float64),
            where=right != 0,
        )


def finite_clip(values: object, lower: float | None = None, upper: float | None = None) -> np.ndarray:
    output = _array(values)
    if lower is not None or upper is not None:
        output = np.clip(
            output,
            -np.inf if lower is None else float(lower),
            np.inf if upper is None else float(upper),
        )
    return np.asarray(output, dtype=np.float64)


def _builder_hash(builder: object, kernel_id: str, output_names: tuple[str, ...]) -> str:
    target = getattr(builder, "func", builder)
    try:
        source = inspect.getsource(target)
    except (OSError, TypeError):
        source = repr(target)
    return hashlib.sha256(
        repr(("native-feature-kernel-v1", kernel_id, output_names, source)).encode("utf-8")
    ).hexdigest()


@dataclass(frozen=True, slots=True)
class NativeStockFeatureKernel:
    """Batch several stock-local array formulas into one graph node."""

    kernel_id: str
    input_names: tuple[str, ...]
    output_names: tuple[str, ...]
    builder: Callable[[Mapping[str, np.ndarray], np.ndarray], Mapping[str, object]]
    scope: str = "stock"
    deterministic: bool = True
    parallel_safe: bool = True
    backend: str = "numba"

    @property
    def source_hash(self) -> str:
        return _builder_hash(self.builder, self.kernel_id, self.output_names)

    def execute(self, panel: PanelView) -> FeatureBatch:
        values = {
            name: (
                _array(panel.column(name))
                if np.asarray(panel.column(name)).dtype.kind in {"b", "i", "u", "f", "c"}
                else np.asarray(panel.column(name))
            )
            for name in self.input_names
        }
        stock_ids = np.asarray(panel.stock_id_by_row, dtype=np.int64)
        built = self.builder(values, stock_ids)
        if not isinstance(built, Mapping):
            raise DataValidationError(f"native feature kernel {self.kernel_id} must return a mapping")
        names = tuple(str(name) for name in built)
        if names != self.output_names:
            raise DataValidationError(
                f"native feature kernel {self.kernel_id} returned columns {names}; "
                f"expected {self.output_names}"
            )
        columns: dict[str, np.ndarray] = {}
        for name in self.output_names:
            output = _array(built[name])
            if output.ndim != 1 or len(output) != panel.row_count:
                raise DataValidationError(
                    f"native feature kernel {self.kernel_id} output {name!r} "
                    f"must align to {panel.row_count} rows; got {output.shape}"
                )
            columns[name] = output
        return FeatureBatch(columns=columns)


@dataclass(frozen=True, slots=True)
class NativeDateFeatureKernel:
    """Batch same-date cross-sectional formulas over a date block."""

    kernel_id: str
    input_names: tuple[str, ...]
    output_names: tuple[str, ...]
    builder: Callable[[Mapping[str, np.ndarray], np.ndarray], Mapping[str, object]]
    scope: str = "date"
    deterministic: bool = True
    parallel_safe: bool = True
    backend: str = "numpy"
    halo: int = 0

    @property
    def source_hash(self) -> str:
        return _builder_hash(self.builder, self.kernel_id, self.output_names)

    def execute(self, panel: PanelView) -> FeatureBatch:
        values = {
            name: np.asarray(panel.column(name), dtype=np.float64)
            for name in self.input_names
        }
        date_ids = np.asarray(panel.date_id_by_row, dtype=np.int64)
        built = self.builder(values, date_ids)
        if not isinstance(built, Mapping):
            raise DataValidationError(f"native date kernel {self.kernel_id} must return a mapping")
        names = tuple(str(name) for name in built)
        if names != self.output_names:
            raise DataValidationError(
                f"native date kernel {self.kernel_id} returned columns {names}; "
                f"expected {self.output_names}"
            )
        columns: dict[str, np.ndarray] = {}
        for name in self.output_names:
            output = np.asarray(built[name], dtype=np.float64)
            if output.ndim != 1 or len(output) != panel.row_count:
                raise DataValidationError(
                    f"native date kernel {self.kernel_id} output {name!r} "
                    f"must align to {panel.row_count} rows; got {output.shape}"
                )
            columns[name] = output
        return FeatureBatch(columns=columns)


def make_native_stock_feature_graph(
    *,
    kernel_id: str,
    input_names: tuple[str, ...],
    output_names: tuple[str, ...],
    builder: Callable[[Mapping[str, np.ndarray], np.ndarray], Mapping[str, object]],
    lookback: int = 0,
    warmup: int = 0,
) -> FeatureGraph:
    kernel = NativeStockFeatureKernel(
        kernel_id=kernel_id,
        input_names=input_names,
        output_names=output_names,
        builder=builder,
    )
    graph = FeatureGraph()
    graph.add(
        node_id=kernel_id,
        outputs=output_names,
        inputs=input_names,
        kernel=kernel,
        scope="stock",
        lookback=lookback,
        warmup=warmup,
        parallel_safe=True,
        backend="numba",
        source_hash=kernel.source_hash,
    )
    return graph


def make_native_date_feature_node(
    *,
    kernel_id: str,
    input_names: tuple[str, ...],
    output_names: tuple[str, ...],
    builder: Callable[[Mapping[str, np.ndarray], np.ndarray], Mapping[str, object]],
    halo: int = 0,
) -> NativeDateFeatureKernel:
    return NativeDateFeatureKernel(
        kernel_id=kernel_id,
        input_names=input_names,
        output_names=output_names,
        builder=builder,
        halo=int(halo),
    )


__all__ = [
    "NativeStockFeatureKernel",
    "NativeDateFeatureKernel",
    "finite_clip",
    "make_native_stock_feature_graph",
    "make_native_date_feature_node",
    "safe_divide",
    "stock_ema",
    "stock_pct_change",
    "stock_rolling",
    "stock_rsi",
    "stock_shift",
]
