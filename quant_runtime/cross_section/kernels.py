"""Deterministic rank, transform and neutralization kernels."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import numpy as np

from ..exceptions import ContractError


def _date_rows(rows_by_date: Iterable[np.ndarray]) -> Iterable[np.ndarray]:
    for rows in rows_by_date:
        yield np.asarray(rows, dtype=np.int64)


def rank_average(values: np.ndarray, rows_by_date: Iterable[np.ndarray]) -> np.ndarray:
    """Average-tie rank, 1-based within each date, with NaN preservation."""
    source = np.asarray(values, dtype=float)
    result = np.full(len(source), np.nan, dtype=float)
    for rows in _date_rows(rows_by_date):
        valid_rows = rows[np.isfinite(source[rows])]
        if len(valid_rows) == 0:
            continue
        order = valid_rows[np.argsort(source[valid_rows], kind="mergesort")]
        ordered_values = source[order]
        start = 0
        while start < len(order):
            end = start + 1
            while end < len(order) and ordered_values[end] == ordered_values[start]:
                end += 1
            result[order[start:end]] = (start + 1 + end) / 2.0
            start = end
    return result


def winsorize(
    values: np.ndarray,
    rows_by_date: Iterable[np.ndarray],
    *,
    lower: float = 0.01,
    upper: float = 0.99,
) -> np.ndarray:
    if not 0 <= lower <= upper <= 1:
        raise ContractError("winsorize bounds must satisfy 0 <= lower <= upper <= 1")
    source = np.asarray(values, dtype=float)
    result = np.array(source, copy=True)
    for rows in _date_rows(rows_by_date):
        valid = np.isfinite(source[rows])
        if not bool(valid.any()):
            continue
        sample = source[rows][valid]
        lo, hi = np.quantile(sample, [lower, upper], method="linear")
        finite_rows = rows[valid]
        result[finite_rows] = np.clip(sample, lo, hi)
    return result


def zscore(
    values: np.ndarray,
    rows_by_date: Iterable[np.ndarray],
    *,
    ddof: int = 0,
) -> np.ndarray:
    if int(ddof) < 0:
        raise ContractError("zscore ddof must be non-negative")
    source = np.asarray(values, dtype=float)
    result = np.full(len(source), np.nan, dtype=float)
    for rows in _date_rows(rows_by_date):
        valid_rows = rows[np.isfinite(source[rows])]
        if len(valid_rows) <= int(ddof):
            continue
        sample = source[valid_rows]
        scale = float(np.std(sample, ddof=int(ddof)))
        if not np.isfinite(scale) or scale == 0:
            continue
        result[valid_rows] = (sample - float(np.mean(sample))) / scale
    return result


def bucketize(
    values: np.ndarray,
    rows_by_date: Iterable[np.ndarray],
    *,
    quantiles: int,
    stock_codes: tuple[str, ...] | None = None,
    asset_id_by_row: np.ndarray | None = None,
) -> np.ndarray:
    if int(quantiles) < 2:
        raise ContractError("quantiles must be at least 2")
    source = np.asarray(values, dtype=float)
    result = np.full(len(source), np.nan, dtype=float)
    codes = stock_codes or ()
    for rows in _date_rows(rows_by_date):
        valid_rows = rows[np.isfinite(source[rows])]
        if len(valid_rows) == 0:
            continue
        if asset_id_by_row is None or not codes:
            order = valid_rows[np.argsort(source[valid_rows], kind="mergesort")]
        else:
            order = valid_rows[
                np.lexsort((
                    np.asarray([codes[int(asset_id_by_row[row])] for row in valid_rows], dtype=object),
                    source[valid_rows],
                ))
            ]
        groups = np.array_split(order, int(quantiles))
        for bucket, group in enumerate(groups, start=1):
            result[group] = float(bucket)
    return result


@dataclass(frozen=True, slots=True)
class NeutralizationResult:
    residual: np.ndarray
    diagnostics: tuple[dict[str, object], ...]

    def __post_init__(self) -> None:
        result = np.array(self.residual, dtype=float, copy=True)
        result.setflags(write=False)
        object.__setattr__(self, "residual", result)
        object.__setattr__(self, "diagnostics", tuple(dict(item) for item in self.diagnostics))


def neutralize(
    values: np.ndarray,
    exposures: np.ndarray,
    rows_by_date: Iterable[np.ndarray],
    *,
    min_samples: int = 3,
    rank_deficiency: str = "nan",
    weights: np.ndarray | None = None,
    groups: np.ndarray | None = None,
) -> NeutralizationResult:
    if rank_deficiency not in {"nan", "zero", "allow"}:
        raise ContractError("rank_deficiency must be nan, zero, or allow")
    source = np.asarray(values, dtype=float)
    matrix = np.asarray(exposures, dtype=float)
    if matrix.ndim != 2 or matrix.shape[0] != len(source):
        raise ContractError("exposures must be a row-aligned two-dimensional array")
    if weights is not None:
        weight_values = np.asarray(weights, dtype=float)
        if weight_values.ndim != 1 or len(weight_values) != len(source):
            raise ContractError("weights must be row-aligned")
    else:
        weight_values = None
    group_values = None if groups is None else np.asarray(groups)
    if group_values is not None and len(group_values) != len(source):
        raise ContractError("groups must be row-aligned")
    residual = np.full(len(source), np.nan, dtype=float)
    diagnostics: list[dict[str, object]] = []
    for date_id, rows in enumerate(_date_rows(rows_by_date)):
        valid = np.isfinite(source[rows]) & np.isfinite(matrix[rows]).all(axis=1)
        if weight_values is not None:
            valid &= np.isfinite(weight_values[rows]) & (weight_values[rows] > 0)
        candidate_rows = rows[valid]
        date_diag: dict[str, object] = {
            "date_id": date_id,
            "samples": int(len(candidate_rows)),
            "rank": 0,
            "condition_number": None,
            "status": "missing",
        }
        if group_values is None:
            group_sets = (candidate_rows,)
        else:
            group_sets = tuple(
                candidate_rows[group_values[candidate_rows] == group]
                for group in sorted(set(group_values[candidate_rows].tolist()), key=lambda value: str(value).casefold())
            )
        for group_rows in group_sets:
            if len(group_rows) < max(int(min_samples), matrix.shape[1] + 1):
                continue
            x = np.column_stack((np.ones(len(group_rows)), matrix[group_rows]))
            y = source[group_rows]
            rank = int(np.linalg.matrix_rank(x))
            date_diag["rank"] = max(int(date_diag["rank"]), rank)
            if rank < x.shape[1] and rank_deficiency == "nan":
                continue
            if rank < x.shape[1] and rank_deficiency == "zero":
                residual[group_rows] = 0.0
                date_diag["status"] = "zero_rank_deficiency"
                continue
            try:
                condition = float(np.linalg.cond(x))
            except np.linalg.LinAlgError:
                condition = float("inf")
            date_diag["condition_number"] = condition
            if weight_values is None:
                beta, *_ = np.linalg.lstsq(x, y, rcond=None)
            else:
                sqrt_weights = np.sqrt(weight_values[group_rows])
                beta, *_ = np.linalg.lstsq(x * sqrt_weights[:, None], y * sqrt_weights, rcond=None)
            residual[group_rows] = y - x @ beta
            date_diag["status"] = "ok"
        diagnostics.append(date_diag)
    return NeutralizationResult(residual, tuple(diagnostics))


__all__ = [
    "NeutralizationResult",
    "bucketize",
    "neutralize",
    "rank_average",
    "winsorize",
    "zscore",
]
