"""Factor combination and orthogonalization tools."""
from __future__ import annotations

from typing import Any, Literal

import numpy as np
import pandas as pd

from .contracts import FactorRunResult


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

    numeric_weights = [float(weight) for weight in weights]
    if not all(np.isfinite(weight) for weight in numeric_weights):
        raise ValueError("weights must be finite")
    total_weight = sum(numeric_weights)
    if total_weight == 0:
        raise ValueError("weights must not sum to zero")
    if len({result.factor_definition.name for result in results}) != len(results):
        raise ValueError("factor names must be unique")
    weights = [w / total_weight for w in weights]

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

    frames: list[pd.Series] = []
    for result, weight in zip(results, weights):
        if not result.factor_records:
            raise ValueError(
                f"factor {result.factor_definition.name} has no stock-date factor_records; re-evaluate it"
            )
        frame = pd.DataFrame(result.factor_records)
        required = {"trade_date", "stock_code", "value"}
        if not required.issubset(frame.columns):
            raise ValueError(f"factor {result.factor_definition.name} factor_records are incomplete")
        frame = frame.loc[:, ["trade_date", "stock_code", "value"]].copy()
        frame["trade_date"] = frame["trade_date"].astype(str)
        frame["stock_code"] = frame["stock_code"].astype(str)
        frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
        frame = frame.dropna(subset=["value"]).set_index(["trade_date", "stock_code"])
        frames.append(frame["value"].rename(result.factor_definition.name) * float(weight))
    aligned = pd.concat(frames, axis=1, join="inner").dropna()
    if aligned.empty:
        raise ValueError("factors have no common finite stock-date rows")
    combined = aligned.sum(axis=1)
    records = [
        {"trade_date": index[0], "stock_code": index[1], "value": float(value)}
        for index, value in combined.items()
    ]

    return {
        "name": name,
        "weights": dict(zip([r.factor_definition.name for r in results], weights)),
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

    factor_names = [result.factor_definition.name for result in results]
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
    frames: list[pd.Series] = []
    for result in results:
        if not result.factor_records:
            raise ValueError(
                f"factor {result.factor_definition.name} has no stock-date factor_records; re-evaluate it"
            )
        frame = pd.DataFrame(result.factor_records)
        required = {"trade_date", "stock_code", "value"}
        if not required.issubset(frame.columns):
            raise ValueError(f"factor {result.factor_definition.name} factor_records are incomplete")
        frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
        frame = frame.dropna(subset=["value"]).set_index(["trade_date", "stock_code"])
        frames.append(frame["value"].rename(result.factor_definition.name))
    aligned = pd.concat(frames, axis=1, join="inner").dropna()
    if aligned.empty:
        raise ValueError("factors have no common finite stock-date rows")
    matrix = aligned.to_numpy(dtype=float)
    centered = matrix - matrix.mean(axis=0, keepdims=True)

    if method == "gram_schmidt":
        components: list[np.ndarray] = []
        for index in range(centered.shape[1]):
            vector = centered[:, index].copy()
            for component in components:
                vector -= float(np.dot(component, vector)) * component
            norm = float(np.linalg.norm(vector))
            components.append(vector / norm if norm > 0 else np.zeros_like(vector))
        output = np.column_stack(components)
        component_names = factor_names
        explained = None
    else:
        u, singular_values, _ = np.linalg.svd(centered, full_matrices=False)
        output = u * singular_values
        component_names = [f"pc_{index + 1}" for index in range(output.shape[1])]
        total = float(np.sum(singular_values**2))
        explained = (
            (singular_values**2 / total).tolist()
            if total > 0
            else [0.0 for _ in singular_values]
        )

    records = []
    for row_index, index in enumerate(aligned.index):
        record = {"trade_date": str(index[0]), "stock_code": str(index[1])}
        record.update({name: float(output[row_index, col]) for col, name in enumerate(component_names)})
        records.append(record)
    result: dict[str, Any] = {
        "method": method,
        "factors": factor_names,
        "component_names": component_names,
        "records": records,
        "row_count": len(records),
    }
    if explained is not None:
        result["explained_variance_ratio"] = explained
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
            if metric and metric.mean_ic is not None:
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
            if metric and metric.ic_ir is not None:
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
) -> dict[str, any]:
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

    # Prefer aligned stock-date exposures; old result objects fall back to IC
    # series so previously serialized diagnostics remain readable.
    factor_series = {}
    correlation_basis = "factor_values"

    for result in results:
        if result.factor_records:
            frame = pd.DataFrame(result.factor_records)
            if {"trade_date", "stock_code", "value"}.issubset(frame.columns):
                frame["trade_date"] = frame["trade_date"].astype(str)
                frame["stock_code"] = frame["stock_code"].astype(str)
                frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
                series = frame.dropna(subset=["value"]).set_index(["trade_date", "stock_code"])["value"]
                factor_series[result.factor_definition.name] = series
                continue
        correlation_basis = "daily_rank_ic"
        daily_records = [r for r in result.daily_records if r.get("horizon") == horizon]

        if not daily_records:
            continue

        dates = [r["trade_date"] for r in daily_records]
        rank_ics = [r.get("rank_ic", r.get("ic", 0)) for r in daily_records]

        df = pd.DataFrame({"date": dates, "rank_ic": rank_ics})
        df["date"] = pd.to_datetime(df["date"])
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

    return {
        "horizon": horizon,
        "correlation_basis": correlation_basis,
        "num_factors": len(factor_names),
        "correlation_matrix": corr_matrix.to_dict(),
        "redundant_pairs": redundant_pairs,
        "threshold": threshold,
        "recommendations": recommendations,
        "summary": {
            "mean_abs_correlation": float(np.abs(corr_matrix.values[np.triu_indices_from(corr_matrix.values, k=1)]).mean()),
            "max_correlation": float(corr_matrix.values[np.triu_indices_from(corr_matrix.values, k=1)].max()),
            "min_correlation": float(corr_matrix.values[np.triu_indices_from(corr_matrix.values, k=1)].min()),
        },
    }
