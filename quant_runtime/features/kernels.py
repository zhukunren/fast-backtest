"""Small deterministic stock-local feature kernels."""
from __future__ import annotations

from typing import Mapping

import numpy as np

from ..exceptions import ContractError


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
    output = np.full(len(values), np.nan, dtype=float)
    offsets = np.asarray(row_space.asset_offsets, dtype=np.int64)
    for start, end in zip(offsets[:-1], offsets[1:], strict=True):
        start_int, end_int = int(start), int(end)
        if periods < end_int - start_int:
            output[start_int + periods : end_int] = values[start_int : end_int - periods]
    return output


def _rolling(values: np.ndarray, window: int, min_periods: int, row_space: object, *, std: bool) -> np.ndarray:
    if window <= 0 or min_periods <= 0 or min_periods > window:
        raise ContractError("rolling window/min_periods are invalid")
    numeric = np.asarray(values, dtype=float)
    output = np.full(len(numeric), np.nan, dtype=float)
    offsets = np.asarray(row_space.asset_offsets, dtype=np.int64)
    for start, end in zip(offsets[:-1], offsets[1:], strict=True):
        start_int, end_int = int(start), int(end)
        for row in range(start_int, end_int):
            left = max(start_int, row - window + 1)
            window_values = numeric[left : row + 1]
            valid = window_values[np.isfinite(window_values)]
            if len(valid) < min_periods:
                continue
            output[row] = float(np.std(valid, ddof=1 if std else 0) if std else np.mean(valid))
    return output


def execute_standard_kernel(
    operation_id: str,
    values: Mapping[str, np.ndarray],
    *,
    params: Mapping[str, object],
    row_space: object,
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
    if operation in {"shift", "lag"}:
        return _shift(_one_input(values), int(params.get("periods", params.get("lag", 1))), row_space)
    if operation in {"rolling_mean", "mean"}:
        window = int(params.get("window", 1))
        min_periods = int(params.get("min_periods", window))
        return _rolling(_one_input(values), window, min_periods, row_space, std=False)
    if operation in {"rolling_std", "std"}:
        window = int(params.get("window", 1))
        min_periods = int(params.get("min_periods", window))
        return _rolling(_one_input(values), window, min_periods, row_space, std=True)
    if operation in {"pct_change", "return"}:
        periods = int(params.get("periods", params.get("window", 1)))
        if periods <= 0:
            raise ContractError("pct_change periods must be positive")
        previous = _shift(_one_input(values), periods, row_space)
        current = np.asarray(_one_input(values), dtype=float)
        with np.errstate(divide="ignore", invalid="ignore"):
            return np.divide(current, previous, out=np.full(len(current), np.nan, dtype=float), where=previous != 0) - 1.0
    if operation == "log":
        value = np.asarray(_one_input(values), dtype=float)
        with np.errstate(invalid="ignore", divide="ignore"):
            return np.log(value)
    raise ContractError(f"unsupported feature operation: {operation_id}")


__all__ = ["execute_standard_kernel"]
