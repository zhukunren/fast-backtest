"""Deterministic positional operations shared by strategy and factor plans."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from threading import Lock

import numpy as np
import pandas as pd
from pandas.api.indexers import BaseIndexer

_RANK_KERNEL = None
_RANK_KERNEL_LOCK = Lock()


def sealed_storage(array: np.ndarray) -> bool:
    """Check that a read-only array is backed only by read-only storage."""
    current = array
    while isinstance(current, np.ndarray):
        if current.flags.writeable:
            return False
        if isinstance(current, np.memmap):
            return current.mode == "r"
        parent = current.base
        if parent is None:
            return True
        if not isinstance(parent, np.ndarray):
            return isinstance(parent, bytes) or (
                isinstance(parent, memoryview) and parent.readonly and isinstance(parent.obj, bytes)
            )
        current = parent
    return False


def _average_sorted_ranks(ordered: np.ndarray) -> np.ndarray:
    ranks = np.empty(len(ordered), dtype=np.float64)
    start = 0
    while start < len(ordered):
        stop = start + 1
        while stop < len(ordered) and ordered[stop] == ordered[start]:
            stop += 1
        ranks[start:stop] = (start + 1 + stop) / 2.0
        start = stop
    return ranks


def _rank_kernel():
    global _RANK_KERNEL
    if _RANK_KERNEL is None:
        with _RANK_KERNEL_LOCK:
            if _RANK_KERNEL is None:
                try:
                    from numba import njit

                    _RANK_KERNEL = njit(nogil=True, cache=True)(_average_sorted_ranks)
                except ImportError:
                    _RANK_KERNEL = _average_sorted_ranks
    return _RANK_KERNEL


def group_offsets(ids: np.ndarray) -> np.ndarray:
    """Offsets for contiguous groups; callers own key sorting and validation."""
    if not len(ids):
        return np.asarray([0], dtype=np.int64)
    return np.concatenate(
        (
            np.asarray([0], dtype=np.int64),
            np.flatnonzero(ids[1:] != ids[:-1]) + 1,
            np.asarray([len(ids)], dtype=np.int64),
        )
    )


def stock_boundaries(stock_ids: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    offsets = group_offsets(stock_ids)
    return offsets[:-1], offsets[1:]


def prefix_mask_by_offsets(codes: np.ndarray, ids: np.ndarray, prefixes: tuple[str, ...]) -> np.ndarray:
    """Classify each contiguous asset once and broadcast its metadata flag."""
    offsets = group_offsets(ids)
    flags = np.asarray([str(codes[int(start)]).startswith(prefixes) for start in offsets[:-1]], dtype=bool)
    return np.repeat(flags, np.diff(offsets))


def group_index(ids: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Stable group permutation and offsets, including the empty layout."""
    order = np.argsort(ids, kind="stable") if np.any(ids[1:] < ids[:-1]) else np.arange(len(ids), dtype=np.int64)
    return order, group_offsets(ids[order])


def grouped_rows(ids: np.ndarray):
    """Sorted groups with stable input order inside each group."""
    order, offsets = group_index(ids)
    for start, stop in zip(offsets[:-1], offsets[1:], strict=True):
        yield int(ids[order[start]]), order[start:stop]


def rank_values(
    values: np.ndarray, *, ascending: bool = True, as_percent: bool = False, method: str = "average"
) -> tuple[np.ndarray, np.ndarray]:
    """One stable-sort ranking primitive with an explicit tie definition."""
    if method not in {"average", "ordinal", "min", "max", "dense"}:
        raise ValueError("unsupported rank method")
    order = np.argsort(values if ascending else -values, kind="stable")
    ordered = values[order]
    if method == "ordinal":
        ranks = np.arange(1, len(order) + 1, dtype=np.float64)
    elif method == "average":
        kernel = _rank_kernel() if ordered.dtype.kind in "biufc" else _average_sorted_ranks
        ranks = kernel(ordered)
    else:
        offsets = group_offsets(ordered)
        positions = {"min": offsets[:-1] + 1, "max": offsets[1:], "dense": np.arange(1, len(offsets))}[method]
        ranks = np.repeat(positions, np.diff(offsets)).astype(np.float64)
    if as_percent:
        ranks /= len(order)
    return order, ranks


def shift_by_offsets(values: np.ndarray, offsets: np.ndarray, periods: int) -> np.ndarray:
    output = np.full(len(values), np.nan, dtype=np.float64)
    if periods < 0:
        return output
    for start, stop in zip(offsets[:-1], offsets[1:], strict=True):
        left, right = int(start), int(stop)
        if periods < right - left:
            output[left + periods : right] = values[left : right - periods]
    return output


class _GroupedRollingIndexer(BaseIndexer):
    """Causal window bounds that reset at every contiguous stock boundary."""

    def __init__(self, offsets: np.ndarray, window: int) -> None:
        super().__init__(window_size=window)
        self.ends = np.arange(1, int(offsets[-1]) + 1, dtype=np.int64)
        group_starts = np.repeat(offsets[:-1], np.diff(offsets))
        self.starts = np.maximum(group_starts, self.ends - window)

    def get_window_bounds(self, num_values=0, min_periods=None, center=None, closed=None, step=None):
        return self.starts, self.ends


_ROLLING_INDEXERS: ContextVar[OrderedDict[tuple[bytes, int], _GroupedRollingIndexer] | None] = ContextVar(
    "_ROLLING_INDEXERS", default=None
)
_ROLLING_INDEX_BUDGET = 16 * 1024**2


@contextmanager
def reuse_rolling_windows() -> Iterator[None]:
    """Retain only reusable row bounds during one feature or signal execution."""
    if _ROLLING_INDEXERS.get() is not None:
        yield
        return
    token = _ROLLING_INDEXERS.set(OrderedDict())
    try:
        yield
    finally:
        _ROLLING_INDEXERS.reset(token)


def _rolling_indexer(offsets: np.ndarray, window: int) -> _GroupedRollingIndexer:
    offsets = np.asarray(offsets, dtype=np.int64)
    cache = _ROLLING_INDEXERS.get()
    size = offsets[-1] * 16 + offsets.nbytes
    if cache is None or size > _ROLLING_INDEX_BUDGET:
        return _GroupedRollingIndexer(offsets, window)
    key = (offsets.tobytes(), window)
    existing = cache.get(key)
    if existing is not None:
        cache.move_to_end(key)
        return existing
    used = sum(item.starts.nbytes + item.ends.nbytes + len(key_bytes) for (key_bytes, _), item in cache.items())
    while cache and (len(cache) >= 8 or used + size > _ROLLING_INDEX_BUDGET):
        (key_bytes, _), old = cache.popitem(last=False)
        used -= old.starts.nbytes + old.ends.nbytes + len(key_bytes)
    created = _GroupedRollingIndexer(offsets, window)
    cache[key] = created
    return created


def rolling_by_offsets(
    values: np.ndarray, offsets: np.ndarray, window: int, min_periods: int, mode: int, *, ddof: int = 1
) -> np.ndarray:
    """Finite-only, Pandas-exact statistics with explicit std degrees of freedom.

    One bounded rolling pass preserves the compensated accumulation used by
    author formulas, including when optional Numba kernels are unavailable.
    """
    if not len(values):
        return np.empty(0, dtype=np.float64)
    numeric = np.asarray(values, dtype=np.float64)
    clean = np.where(np.isfinite(numeric), numeric, np.nan)
    rolling = pd.Series(clean, copy=False).rolling(_rolling_indexer(offsets, window), min_periods=min_periods)
    operations = {0: rolling.mean, 1: rolling.std, 2: rolling.sum, 3: rolling.min, 4: rolling.max}
    operation = operations[mode]
    return (operation(ddof=ddof) if mode == 1 else operation()).to_numpy(dtype=np.float64)


def rolling_parameters(window, min_periods, mode, ddof):
    window = int(window)
    minimum = window if min_periods is None else int(min_periods)
    if window <= 0 or minimum <= 0 or minimum > window:
        raise ValueError("rolling window/min_periods are invalid")
    mode_code = {"mean": 0, "std": 1, "sum": 2, "min": 3, "max": 4}.get(str(mode).casefold())
    if mode_code is None:
        raise ValueError(f"unsupported rolling mode: {mode!r}")
    if type(ddof) is not int or ddof < 0:
        raise ValueError("rolling ddof must be a nonnegative integer")
    return window, minimum, mode_code


def safe_divide(numerator: object, denominator: object) -> np.ndarray:
    left, right = np.broadcast_arrays(
        np.asarray(numerator, dtype=np.float64), np.asarray(denominator, dtype=np.float64)
    )
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.divide(left, right, out=np.full(left.shape, np.nan, dtype=np.float64), where=right != 0)


def topological_order(dependencies: Mapping[str, set[str]]) -> tuple[str, ...]:
    """Stable Kahn order; graph owners validate their input/reference contracts."""
    pending = {name: set(inputs) for name, inputs in dependencies.items()}
    dependents = {name: set() for name in pending}
    for name, inputs in pending.items():
        for dependency in inputs:
            dependents[dependency].add(name)
    ready = sorted((name for name, inputs in pending.items() if not inputs), key=str.casefold)
    ordered: list[str] = []
    while ready:
        name = ready.pop(0)
        ordered.append(name)
        for dependent in sorted(dependents[name], key=str.casefold):
            pending[dependent].remove(name)
            if not pending[dependent]:
                ready.append(dependent)
                ready.sort(key=str.casefold)
    if len(ordered) != len(pending):
        raise ValueError("feature graph contains a dependency cycle")
    return tuple(ordered)
