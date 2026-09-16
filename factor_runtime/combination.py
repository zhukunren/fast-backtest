"""Factor combination and orthogonalization tools."""
from __future__ import annotations

from typing import Any, Literal

import numpy as np
import pandas as pd

from .contracts import FactorRunResult


def _factor_names(results: list[FactorRunResult]) -> list[str]:
    names = [result.factor_definition.name for result in results]
    if len(set(names)) != len(names):
        raise ValueError("factor names must be unique")
    return names


def _factor_series(result: FactorRunResult) -> pd.Series:
    name = result.factor_definition.name
    frame = pd.DataFrame(result.factor_records)
    required = {"trade_date", "stock_code", "value"}
    if not required.issubset(frame.columns):
        raise ValueError(f"factor {name} factor_records are incomplete")
    frame = frame.loc[:, ["trade_date", "stock_code", "value"]].copy()
    if frame[["trade_date", "stock_code"]].isna().any().any():
        raise ValueError(f"factor {name} has missing stock-date keys")
    frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="raise").dt.strftime("%Y-%m-%d")
    frame["stock_code"] = frame["stock_code"].astype(str).str.strip().str.upper()
    if frame["trade_date"].isna().any() or frame["stock_code"].eq("").any():
        raise ValueError(f"factor {name} has missing stock-date keys")
    if frame.duplicated(["trade_date", "stock_code"]).any():
        raise ValueError(f"factor {name} has duplicate stock-date keys")
    frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
    frame = frame.loc[np.isfinite(frame["value"].to_numpy(dtype=float))]
    return frame.set_index(["trade_date", "stock_code"])["value"].rename(name).sort_index()


def _aligned_factor_values(results: list[FactorRunResult]) -> pd.DataFrame:
    aligned = pd.concat([_factor_series(result) for result in results], axis=1, join="inner").dropna()
    if aligned.empty:
        raise ValueError("factors have no common finite stock-date rows")
    return aligned.sort_index()


def combine_factors_weighted(
    results: list[FactorRunResult],
    weights: list[float] | None = None,
    *,
    name: str = "combined_factor",
) -> dict[str, Any]:
    """Combine multiple factors with specified weights.

    Args:
        results: List of factor evaluation results
        weights: Weights for each factor (default: equal weights)
        name: Name for the combined factor

    Returns:
        Dictionary with combined factor values per date
    """
    if len(results) < 2:
        raise ValueError("Need at least 2 factors to combine")

    if weights is None:
        weights = [1.0 / len(results)] * len(results)

    if len(weights) != len(results):
        raise ValueError(f"Number of weights ({len(weights)}) must match number of factors ({len(results)})")

    numeric_weights = np.asarray(weights, dtype=float)
    if not np.isfinite(numeric_weights).all():
        raise ValueError("weights must be finite")
    scale = float(np.max(np.abs(numeric_weights)))
    if scale == 0:
        raise ValueError("weights must not sum to zero")
    numeric_weights = numeric_weights / scale
    total_weight = float(np.sum(numeric_weights))
    if total_weight == 0:
        raise ValueError("weights must not sum to zero")
    factor_names = _factor_names(results)
    weights = (numeric_weights / total_weight).tolist()
    if not np.isfinite(weights).all():
        raise ValueError("normalized weights must be finite")

    missing_records = [
        result.factor_definition.name for result in results if not result.factor_records
    ]
    if missing_records:
        return {
            "name": name,
            "weights": dict(zip([r.factor_definition.name for r in results], weights)),
            "records": [],
            "row_count": 0,
            "status": "invalid",
            "diagnostic": (
                "raw stock-date factor_records are required; re-evaluate factors before combining: "
                + ", ".join(missing_records)
            ),
        }

    aligned = _aligned_factor_values(results)
    combined = aligned.mul(weights, axis=1).sum(axis=1, skipna=False)
    if not np.isfinite(combined.to_numpy()).all():
        raise ValueError("combined factor values must be finite")
    records = [
        {"trade_date": index[0], "stock_code": index[1], "value": float(value)}
        for index, value in combined.items()
    ]

    return {
        "name": name,
        "weights": dict(zip(factor_names, weights)),
        "records": records,
        "row_count": len(records),
    }


def orthogonalize_factors(
    results: list[FactorRunResult],
    method: Literal["gram_schmidt", "pca"] = "gram_schmidt",
) -> dict[str, Any]:
    """Orthogonalize factors to remove redundancy.

    Args:
        results: List of factor evaluation results
        method: Orthogonalization method

    Returns:
        Dictionary with orthogonalization results
    """
    if len(results) < 2:
        raise ValueError("Need at least 2 factors to orthogonalize")

    if method not in {"gram_schmidt", "pca"}:
        raise ValueError(f"Unknown method: {method}")

    factor_names = _factor_names(results)
    missing_records = [name for name, result in zip(factor_names, results) if not result.factor_records]
    if missing_records:
        return {
            "method": method,
            "factors": factor_names,
            "records": [],
            "row_count": 0,
            "status": "invalid",
            "diagnostic": (
                "raw stock-date factor_records are required; re-evaluate factors before orthogonalizing: "
                + ", ".join(missing_records)
            ),
        }
    aligned = _aligned_factor_values(results)
    component_names = factor_names if method == "gram_schmidt" else [
        f"pc_{index + 1}" for index in range(len(factor_names))
    ]
    records = []
    daily_diagnostics = []
    aggregate_variance = np.zeros(len(factor_names))
    # Fit each observed cross-section independently; future dates must not
    # change any previously emitted factor value.
    for trade_date, daily in aligned.groupby(level="trade_date", sort=True):
        matrix = daily.to_numpy(dtype=float)
        centered = matrix - matrix.mean(axis=0, keepdims=True)
        output = np.zeros_like(centered)
        diagnostic: dict[str, Any] = {"trade_date": trade_date, "count": len(daily)}
        if method == "gram_schmidt":
            for index in range(centered.shape[1]):
                vector = centered[:, index].copy()
                for previous in range(index):
                    component = output[:, previous]
                    vector -= float(np.dot(component, vector)) * component
                norm = float(np.linalg.norm(vector))
                tolerance = np.finfo(float).eps * max(centered.shape) * float(np.linalg.norm(centered[:, index]))
                if norm > tolerance:
                    output[:, index] = vector / norm
            diagnostic["rank"] = int(np.count_nonzero(np.any(output != 0, axis=0)))
        else:
            u, singular_values, loadings = np.linalg.svd(centered, full_matrices=False)
            # SVD signs are arbitrary; anchor each component to its largest loading.
            signs = np.sign(loadings[np.arange(len(loadings)), np.argmax(np.abs(loadings), axis=1)])
            output[:, :len(singular_values)] = u * singular_values * signs
            variances = np.zeros(len(factor_names))
            variances[:len(singular_values)] = singular_values**2
            aggregate_variance += variances
            total = float(variances.sum())
            diagnostic["explained_variance_ratio"] = (variances / total).tolist() if total else variances.tolist()
        daily_diagnostics.append(diagnostic)
        for row_index, index in enumerate(daily.index):
            record = {"trade_date": str(index[0]), "stock_code": str(index[1])}
            record.update({name: float(output[row_index, col]) for col, name in enumerate(component_names)})
            records.append(record)
    result: dict[str, Any] = {
        "method": method,
        "factors": factor_names,
        "component_names": component_names,
        "records": records,
        "row_count": len(records),
        "fit_scope": "per_trade_date",
        "daily_diagnostics": daily_diagnostics,
    }
    if method == "pca":
        total = float(aggregate_variance.sum())
        result["explained_variance_ratio"] = (
            (aggregate_variance / total).tolist() if total else aggregate_variance.tolist()
        )
    return result


def optimize_factor_weights(
    results: list[FactorRunResult],
    horizon: int,
    *,
    method: Literal["ic_weighted", "ir_weighted", "equal"] = "ir_weighted",
) -> dict[str, float]:
    """Optimize factor weights based on historical performance.

    Args:
        results: List of factor evaluation results
        horizon: Horizon to optimize for
        method: Weighting method

    Returns:
        Dictionary mapping factor names to optimal weights
    """
    if len(results) < 2:
        raise ValueError("Need at least 2 factors to optimize")
    _factor_names(results)

    weights = {}

    if method == "equal":
        # Equal weights
        for result in results:
            weights[result.factor_definition.name] = 1.0 / len(results)

    elif method == "ic_weighted":
        # Weight by mean IC
        ics = []
        for result in results:
            metric = next((m for m in result.metrics if m.horizon == horizon), None)
            if metric and metric.mean_ic is not None and np.isfinite(metric.mean_ic):
                ics.append(max(0, metric.mean_ic))  # Only positive ICs
            else:
                ics.append(0)

        total_ic = sum(ics)
        if total_ic > 0:
            for result, ic in zip(results, ics):
                weights[result.factor_definition.name] = ic / total_ic
        else:
            # Fall back to equal weights
            for result in results:
                weights[result.factor_definition.name] = 1.0 / len(results)

    elif method == "ir_weighted":
        # Weight by IC IR (information ratio)
        irs = []
        for result in results:
            metric = next((m for m in result.metrics if m.horizon == horizon), None)
            if metric and metric.ic_ir is not None and np.isfinite(metric.ic_ir):
                irs.append(max(0, metric.ic_ir))  # Only positive IRs
            else:
                irs.append(0)

        total_ir = sum(irs)
        if total_ir > 0:
            for result, ir in zip(results, irs):
                weights[result.factor_definition.name] = ir / total_ir
        else:
            # Fall back to equal weights
            for result in results:
                weights[result.factor_definition.name] = 1.0 / len(results)

    else:
        raise ValueError(f"Unknown method: {method}")

    return weights


def analyze_factor_correlation(
    results: list[FactorRunResult],
    horizon: int,
    *,
    threshold: float = 0.7,
) -> dict[str, Any]:
    """Analyze factor correlation and identify redundant factors.

    Args:
        results: List of factor evaluation results
        horizon: Horizon to analyze
        threshold: Correlation threshold for redundancy detection

    Returns:
        Analysis results with correlation matrix and recommendations
    """
    if len(results) < 2:
        raise ValueError("Need at least 2 factors to analyze")
    _factor_names(results)
    if not np.isfinite(threshold) or not 0 <= threshold <= 1:
        raise ValueError("threshold must be finite and in [0, 1]")

    # Prefer aligned stock-date exposures; old result objects fall back to IC
    # series so previously serialized diagnostics remain readable.
    factor_series = {}
    use_factor_values = all(result.factor_records for result in results)
    correlation_basis = "factor_values" if use_factor_values else "daily_rank_ic"

    for result in results:
        if use_factor_values:
            factor_series[result.factor_definition.name] = _factor_series(result)
            continue
        daily_records = [r for r in result.daily_records if r.get("horizon") == horizon]

        if not daily_records:
            continue

        dates = [r["trade_date"] for r in daily_records]
        rank_ics = [r.get("rank_ic", r.get("ic")) for r in daily_records]

        df = pd.DataFrame({"date": dates, "rank_ic": rank_ics})
        df["date"] = pd.to_datetime(df["date"], errors="raise").dt.normalize()
        if df["date"].isna().any() or df["date"].duplicated().any():
            raise ValueError(f"factor {result.factor_definition.name} has missing or duplicate daily dates")
        df["rank_ic"] = pd.to_numeric(df["rank_ic"], errors="coerce").replace([np.inf, -np.inf], np.nan)
        df = df.set_index("date")

        factor_series[result.factor_definition.name] = df["rank_ic"]

    if len(factor_series) < 2:
        return {
            "error": f"Insufficient factors with data at horizon {horizon}",
            "factors_with_data": list(factor_series.keys()),
        }

    # Build correlation matrix
    df_combined = pd.DataFrame(factor_series)
    corr_matrix = df_combined.corr()

    # Find highly correlated pairs
    redundant_pairs = []
    factor_names = corr_matrix.columns.tolist()

    for i in range(len(factor_names)):
        for j in range(i + 1, len(factor_names)):
            corr = corr_matrix.iloc[i, j]
            if abs(corr) >= threshold:
                redundant_pairs.append({
                    "factor_a": factor_names[i],
                    "factor_b": factor_names[j],
                    "correlation": float(corr),
                })

    # Generate recommendations
    recommendations = []

    if redundant_pairs:
        recommendations.append(
            f"Found {len(redundant_pairs)} highly correlated factor pairs (|corr| >= {threshold})"
        )
        recommendations.append("Consider:")
        recommendations.append("  1. Keeping only the factor with higher IR")
        recommendations.append("  2. Orthogonalizing factors to remove redundancy")
        recommendations.append("  3. Using PCA to extract independent components")
    else:
        recommendations.append("No highly correlated factors detected")
        recommendations.append("Factors appear to be relatively independent")

    pair_values = corr_matrix.values[np.triu_indices_from(corr_matrix.values, k=1)]
    finite_pairs = pair_values[np.isfinite(pair_values)]
    return {
        "horizon": horizon,
        "correlation_basis": correlation_basis,
        "num_factors": len(factor_names),
        "correlation_matrix": corr_matrix.astype(object).where(corr_matrix.notna(), None).to_dict(),
        "redundant_pairs": redundant_pairs,
        "threshold": threshold,
        "recommendations": recommendations,
        "summary": {
            "mean_abs_correlation": float(np.abs(finite_pairs).mean()) if len(finite_pairs) else None,
            "max_correlation": float(finite_pairs.max()) if len(finite_pairs) else None,
            "min_correlation": float(finite_pairs.min()) if len(finite_pairs) else None,
        },
    }
