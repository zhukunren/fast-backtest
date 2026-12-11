"""Deterministic rank, transform and neutralization kernels."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import numpy as np

from core.numerics.array_ops import rank_values

from ..exceptions import ContractError


def _date_rows(rows_by_date: Iterable[np.ndarray]) -> Iterable[np.ndarray]:
    for rows in rows_by_date:
        yield np.asarray(rows, dtype=np.int64)


def rank_average(values: np.ndarray, rows_by_date: Iterable[np.ndarray], *, pct: bool = False) -> np.ndarray:
    """Average-tie rank, 1-based within each date, with NaN preservation."""
    source = np.asarray(values, dtype=float)
    result = np.full(len(source), np.nan, dtype=float)
    for rows in _date_rows(rows_by_date):
        valid_rows = rows[np.isfinite(source[rows])]
        if len(valid_rows) == 0:
            continue
        order, ranks = rank_values(source[valid_rows])
        if pct:
            ranks = ranks / len(valid_rows)
        result[valid_rows[order]] = ranks
    return result


def winsorize(
    values: np.ndarray, rows_by_date: Iterable[np.ndarray], *, lower: float = 0.01, upper: float = 0.99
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


def zscore(values: np.ndarray, rows_by_date: Iterable[np.ndarray], *, ddof: int = 0) -> np.ndarray:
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
                np.lexsort(
                    (
                        np.asarray([codes[int(asset_id_by_row[row])] for row in valid_rows], dtype=object),
                        source[valid_rows],
                    )
                )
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


def _finite_float(value: object) -> float | None:
    """Return a native finite float so diagnostics can be encoded as strict JSON."""
    try:
        numeric = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return numeric if np.isfinite(numeric) else None


def _exposure_names(exposure_names: Iterable[str] | None, width: int) -> tuple[str, ...]:
    if exposure_names is None:
        return tuple(f"exposure_{index}" for index in range(width))
    if isinstance(exposure_names, str):
        raise ContractError("exposure_names must contain one name per exposure column")
    try:
        names = tuple(exposure_names)
    except TypeError as exc:
        raise ContractError("exposure_names must contain one name per exposure column") from exc
    if len(names) != width:
        raise ContractError("exposure_names must contain one name per exposure column")
    if any(not isinstance(name, str) or not name.strip() for name in names):
        raise ContractError("exposure_names must contain non-empty strings")
    normalized = tuple(name.strip() for name in names)
    if len(set(normalized)) != len(normalized):
        raise ContractError("exposure_names must be unique")
    return normalized


def _diagnostic_weights(rows: np.ndarray, weights: np.ndarray | None, *, scale: float) -> np.ndarray:
    if weights is None:
        return np.ones(len(rows), dtype=float)
    return np.asarray(weights[rows], dtype=float) / scale


def _weighted_mean_and_std(values: np.ndarray, weights: np.ndarray) -> tuple[float | None, float | None]:
    if len(values) == 0:
        return None, None
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        total_weight = float(np.sum(weights))
        if not np.isfinite(total_weight) or total_weight <= 0:
            return None, None
        mean = float(np.sum(weights * values) / total_weight)
        variance = float(np.sum(weights * (values - mean) ** 2) / total_weight)
    if np.isfinite(variance) and variance < 0:
        variance = 0.0
    return _finite_float(mean), _finite_float(np.sqrt(variance))


def _weighted_correlation(left: np.ndarray, right: np.ndarray, weights: np.ndarray) -> float | None:
    if len(left) < 2:
        return None
    left_mean, _ = _weighted_mean_and_std(left, weights)
    right_mean, _ = _weighted_mean_and_std(right, weights)
    if left_mean is None or right_mean is None:
        return None
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        total_weight = float(np.sum(weights))
        left_delta = left - left_mean
        right_delta = right - right_mean
        left_variance = float(np.sum(weights * left_delta**2) / total_weight)
        right_variance = float(np.sum(weights * right_delta**2) / total_weight)
        covariance = float(np.sum(weights * left_delta * right_delta) / total_weight)
        denominator = float(np.sqrt(left_variance * right_variance))
        correlation = covariance / denominator if denominator > 0 else np.nan
    finite = _finite_float(correlation)
    return None if finite is None else float(np.clip(finite, -1.0, 1.0))


def _weighted_average(values: np.ndarray, weights: np.ndarray) -> float | None:
    finite = np.isfinite(values) & np.isfinite(weights) & (weights > 0)
    if not bool(finite.any()):
        return None
    return _weighted_mean_and_std(values[finite], weights[finite])[0]


def least_squares_coefficients(design: np.ndarray, values: np.ndarray, weights: np.ndarray | None = None) -> np.ndarray:
    """Solve an explicitly prepared OLS/WLS design without changing its row order."""
    if weights is None:
        coefficients, *_ = np.linalg.lstsq(design, values, rcond=None)
    else:
        sqrt_weights = np.sqrt(weights)
        coefficients, *_ = np.linalg.lstsq(design * sqrt_weights[:, None], values * sqrt_weights, rcond=None)
    return coefficients


def neutralize(
    values: np.ndarray,
    exposures: np.ndarray,
    rows_by_date: Iterable[np.ndarray],
    *,
    min_samples: int = 3,
    rank_deficiency: str = "nan",
    weights: np.ndarray | None = None,
    groups: np.ndarray | None = None,
    exposure_names: Iterable[str] | None = None,
) -> NeutralizationResult:
    if rank_deficiency not in {"nan", "zero", "allow"}:
        raise ContractError("rank_deficiency must be nan, zero, or allow")
    if int(min_samples) != min_samples or int(min_samples) < 1:
        raise ContractError("min_samples must be a positive integer")
    source = np.asarray(values, dtype=float)
    if source.ndim != 1:
        raise ContractError("values must be one-dimensional")
    matrix = np.asarray(exposures, dtype=float)
    if matrix.ndim != 2 or matrix.shape[0] != len(source):
        raise ContractError("exposures must be a row-aligned two-dimensional array")
    names = _exposure_names(exposure_names, matrix.shape[1])
    if weights is not None:
        weight_values = np.asarray(weights, dtype=float)
        if weight_values.ndim != 1 or len(weight_values) != len(source):
            raise ContractError("weights must be row-aligned")
    else:
        weight_values = None
    group_values = None if groups is None else np.asarray(groups)
    if group_values is not None and (group_values.ndim != 1 or len(group_values) != len(source)):
        raise ContractError("groups must be row-aligned")
    residual = np.full(len(source), np.nan, dtype=float)
    diagnostics: list[dict[str, object]] = []
    for date_id, rows in enumerate(_date_rows(rows_by_date)):
        valid = np.isfinite(source[rows]) & np.isfinite(matrix[rows]).all(axis=1)
        if weight_values is not None:
            valid &= np.isfinite(weight_values[rows]) & (weight_values[rows] > 0)
        if group_values is not None:
            if np.issubdtype(group_values.dtype, np.number):
                valid &= np.isfinite(group_values[rows])
            else:
                valid &= np.asarray(
                    [value is not None and value == value and bool(str(value).strip()) for value in group_values[rows]],
                    dtype=bool,
                )
        candidate_rows = rows[valid]
        date_diag: dict[str, object] = {
            "date_id": date_id,
            "samples": int(len(candidate_rows)),
            "rank": 0,
            "condition_number": None,
            "status": "missing",
            "candidate_samples": int(len(candidate_rows)),
            "fitted_samples": 0,
            "excluded_samples": int(len(candidate_rows)),
            "residual_samples": 0,
            "group_count": 0,
            "fitted_group_count": 0,
            "status_counts": {
                "ok": 0,
                "insufficient_samples": 0,
                "rank_deficiency": 0,
                "rank_deficiency_allowed": 0,
                "zero_rank_deficiency": 0,
            },
            "weighted": weight_values is not None,
            "grouped": group_values is not None,
            "effective_sample_weight": None,
            "r_squared": None,
            "explained_variance": None,
            "residual_mean": None,
            "residual_std": None,
            "coefficient_status": "not_available",
            "mean_intercept": None,
            "mean_coefficients": {name: None for name in names},
            "exposure_correlations": {name: {"pre": None, "post": None} for name in names},
        }
        if group_values is None:
            group_sets = (candidate_rows,) if len(candidate_rows) else ()
        else:
            group_sets = tuple(
                candidate_rows[group_values[candidate_rows] == group]
                for group in sorted(set(group_values[candidate_rows].tolist()), key=lambda value: str(value).casefold())
            )
        date_diag["group_count"] = int(len(group_sets))
        if weight_values is None or len(candidate_rows) == 0:
            weight_scale = 1.0
        else:
            weight_scale = float(np.max(weight_values[candidate_rows]))
        fitted_rows: list[np.ndarray] = []
        fitted_values: list[np.ndarray] = []
        fitted_residuals: list[np.ndarray] = []
        fitted_weights: list[np.ndarray] = []
        model_weights: list[float] = []
        model_betas: list[np.ndarray] = []
        total_sse = 0.0
        total_sst = 0.0
        status_counts = date_diag["status_counts"]
        assert isinstance(status_counts, dict)
        for group_rows in group_sets:
            if len(group_rows) < max(int(min_samples), matrix.shape[1] + 1):
                status_counts["insufficient_samples"] = int(status_counts["insufficient_samples"]) + 1
                continue
            x = np.column_stack((np.ones(len(group_rows)), matrix[group_rows]))
            y = source[group_rows]
            rank = int(np.linalg.matrix_rank(x))
            date_diag["rank"] = max(int(date_diag["rank"]), rank)
            is_rank_deficient = rank < x.shape[1]
            if is_rank_deficient and rank_deficiency == "nan":
                status_counts["rank_deficiency"] = int(status_counts["rank_deficiency"]) + 1
                continue
            if is_rank_deficient and rank_deficiency == "zero":
                residual[group_rows] = 0.0
                date_diag["status"] = "zero_rank_deficiency"
                status_counts["zero_rank_deficiency"] = int(status_counts["zero_rank_deficiency"]) + 1
                continue
            try:
                condition = float(np.linalg.cond(x))
            except np.linalg.LinAlgError:
                condition = float("inf")
            date_diag["condition_number"] = _finite_float(condition)
            beta = least_squares_coefficients(x, y, None if weight_values is None else weight_values[group_rows])
            group_residual = y - x @ beta
            residual[group_rows] = group_residual
            date_diag["status"] = "ok"
            fit_status = "rank_deficiency_allowed" if is_rank_deficient else "ok"
            status_counts[fit_status] = int(status_counts[fit_status]) + 1
            diagnostic_weights = _diagnostic_weights(group_rows, weight_values, scale=weight_scale)
            fitted_rows.append(group_rows)
            fitted_values.append(y)
            fitted_residuals.append(group_residual)
            fitted_weights.append(diagnostic_weights)
            model_weights.append(float(np.sum(diagnostic_weights)))
            model_betas.append(np.asarray(beta, dtype=float))
            with np.errstate(over="ignore", invalid="ignore"):
                group_mean, _ = _weighted_mean_and_std(y, diagnostic_weights)
                if group_mean is not None:
                    total_sse += float(np.sum(diagnostic_weights * group_residual**2))
                    total_sst += float(np.sum(diagnostic_weights * (y - group_mean) ** 2))
        fitted_samples = sum(len(group_rows) for group_rows in fitted_rows)
        date_diag["fitted_samples"] = int(fitted_samples)
        date_diag["excluded_samples"] = int(len(candidate_rows) - fitted_samples)
        date_diag["fitted_group_count"] = int(len(fitted_rows))
        output_rows = candidate_rows[np.isfinite(residual[candidate_rows])]
        date_diag["residual_samples"] = int(len(output_rows))
        if len(output_rows):
            output_weights = _diagnostic_weights(output_rows, weight_values, scale=weight_scale)
            residual_mean, residual_std = _weighted_mean_and_std(residual[output_rows], output_weights)
            date_diag["residual_mean"] = residual_mean
            date_diag["residual_std"] = residual_std
            if weight_values is None:
                date_diag["effective_sample_weight"] = float(len(output_rows))
            else:
                date_diag["effective_sample_weight"] = _finite_float(np.sum(weight_values[output_rows]))
        if fitted_rows:
            all_rows = np.concatenate(fitted_rows)
            all_values = np.concatenate(fitted_values)
            all_residuals = np.concatenate(fitted_residuals)
            all_weights = np.concatenate(fitted_weights)
            if np.isfinite(total_sse) and np.isfinite(total_sst) and total_sst > 0:
                fit_quality = _finite_float(1.0 - total_sse / total_sst)
                date_diag["r_squared"] = fit_quality
                date_diag["explained_variance"] = fit_quality
            beta_matrix = np.vstack(model_betas)
            aggregate_weights = np.asarray(model_weights, dtype=float)
            if int(status_counts["rank_deficiency_allowed"]) == 0:
                date_diag["coefficient_status"] = "identified"
                date_diag["mean_intercept"] = _weighted_average(beta_matrix[:, 0], aggregate_weights)
                date_diag["mean_coefficients"] = {
                    name: _weighted_average(beta_matrix[:, column + 1], aggregate_weights)
                    for column, name in enumerate(names)
                }
            else:
                date_diag["coefficient_status"] = "rank_deficient"
            date_diag["exposure_correlations"] = {
                name: {
                    "pre": _weighted_correlation(all_values, matrix[all_rows, column], all_weights),
                    "post": _weighted_correlation(all_residuals, matrix[all_rows, column], all_weights),
                }
                for column, name in enumerate(names)
            }
        diagnostics.append(date_diag)
    return NeutralizationResult(residual, tuple(diagnostics))


__all__ = ["NeutralizationResult", "bucketize", "neutralize", "rank_average", "winsorize", "zscore"]
