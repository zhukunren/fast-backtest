"""Numba rolling primitives for native strategy feature graphs."""
from __future__ import annotations

import math

import numpy as np


def _build_numba_sum_stats() -> object:
    from numba import njit

    @njit(nogil=True, cache=True)
    def rolling(values, stock_ids, window, min_periods, mode):
        output = np.full(values.shape[0], np.nan, dtype=np.float64)
        stock_start = 0
        count = 0
        total = 0.0
        total_square = 0.0
        for row in range(values.shape[0]):
            if row > 0 and stock_ids[row] != stock_ids[row - 1]:
                stock_start = row
                count = 0
                total = 0.0
                total_square = 0.0
            outgoing = row - window
            if outgoing >= stock_start:
                old = values[outgoing]
                if np.isfinite(old):
                    count -= 1
                    total -= old
                    total_square -= old * old
            value = values[row]
            if np.isfinite(value):
                count += 1
                total += value
                total_square += value * value
            if count < min_periods:
                continue
            if mode == 0:
                output[row] = total / count
            elif mode == 1 and count > 1:
                variance = (total_square - count * (total / count) ** 2) / (count - 1)
                output[row] = math.sqrt(max(0.0, variance))
            elif mode == 2:
                output[row] = total
        return output

    return rolling


def _build_numba_extrema() -> object:
    from numba import njit

    @njit(nogil=True, cache=True)
    def rolling(values, stock_ids, window, min_periods, mode):
        output = np.full(values.shape[0], np.nan, dtype=np.float64)
        queue_capacity = max(2, window + 1)
        queue = np.empty(queue_capacity, dtype=np.int64)
        stock_start = 0
        count = 0
        head = 0
        tail = 0
        for row in range(values.shape[0]):
            if row > 0 and stock_ids[row] != stock_ids[row - 1]:
                stock_start = row
                count = 0
                head = 0
                tail = 0
            left = max(stock_start, row - window + 1)
            outgoing = row - window
            if outgoing >= stock_start and np.isfinite(values[outgoing]):
                count -= 1
            value = values[row]
            if np.isfinite(value):
                count += 1
                while tail > head:
                    last_index = queue[(tail - 1) % queue_capacity]
                    if (mode == 3 and values[last_index] < value) or (
                        mode == 4 and values[last_index] > value
                    ):
                        break
                    tail -= 1
                queue[tail % queue_capacity] = row
                tail += 1
            while tail > head and queue[head % queue_capacity] < left:
                head += 1
            if count >= min_periods:
                output[row] = values[queue[head % queue_capacity]]
        return output

    return rolling


def build_numba_rolling() -> object:
    """Build an O(n) stock-bounded rolling statistic dispatcher."""
    sum_stats = _build_numba_sum_stats()
    extrema = _build_numba_extrema()

    from numba import njit

    @njit(nogil=True, cache=True)
    def rolling(values, stock_ids, window, min_periods, mode):
        if mode <= 2:
            return sum_stats(values, stock_ids, window, min_periods, mode)
        return extrema(values, stock_ids, window, min_periods, mode)

    return rolling


__all__ = ["build_numba_rolling"]
