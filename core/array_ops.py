"""Deterministic positional operations shared by strategy and factor plans."""
from __future__ import annotations

from collections.abc import Mapping

import numpy as np


def group_offsets(ids: np.ndarray) -> np.ndarray:
    """Offsets for contiguous groups; callers own key sorting and validation."""
    if not len(ids):
        return np.asarray([0], dtype=np.int64)
    return np.concatenate((
        np.asarray([0], dtype=np.int64),
        np.flatnonzero(ids[1:] != ids[:-1]) + 1,
        np.asarray([len(ids)], dtype=np.int64),
    ))


def stock_boundaries(stock_ids: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    offsets = group_offsets(stock_ids)
    return offsets[:-1], offsets[1:]


def group_index(ids: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Stable group permutation and offsets, including the empty layout."""
    order = (
        np.argsort(ids, kind="stable")
        if np.any(ids[1:] < ids[:-1])
        else np.arange(len(ids), dtype=np.int64)
    )
    return order, group_offsets(ids[order])


def grouped_rows(ids: np.ndarray):
    """Sorted groups with stable input order inside each group."""
    order, offsets = group_index(ids)
    for start, stop in zip(offsets[:-1], offsets[1:], strict=True):
        yield int(ids[order[start]]), order[start:stop]


def rank_values(
    values: np.ndarray, *, ascending: bool = True, as_percent: bool = False,
) -> tuple[np.ndarray, np.ndarray]:
    """Stable sort plus average-tie ranks of already filtered finite values."""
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


def shift_by_offsets(values: np.ndarray, offsets: np.ndarray, periods: int) -> np.ndarray:
    output = np.full(len(values), np.nan, dtype=np.float64)
    if periods < 0:
        return output
    for start, stop in zip(offsets[:-1], offsets[1:], strict=True):
        left, right = int(start), int(stop)
        if periods < right - left:
            output[left + periods:right] = values[left:right - periods]
    return output


def rolling_by_offsets(
    values: np.ndarray,
    offsets: np.ndarray,
    window: int,
    min_periods: int,
    mode: int,
) -> np.ndarray:
    """Finite-only reference statistics; std uses sample variance (ddof=1)."""
    output = np.full(len(values), np.nan, dtype=np.float64)
    for start, stop in zip(offsets[:-1], offsets[1:], strict=True):
        left, right = int(start), int(stop)
        for row in range(left, right):
            sample = values[max(left, row - window + 1):row + 1]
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
