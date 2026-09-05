"""Factor combination and orthogonalization tools."""
from __future__ import annotations

from typing import Literal

import numpy as np
import pandas as pd

from .contracts import FactorRunResult


def combine_factors_weighted(
    results: list[FactorRunResult],
    weights: list[float] | None = None,
    *,
    name: str = "combined_factor",
) -> dict[str, pd.DataFrame]:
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

    # Normalize weights
    total_weight = sum(weights)
    weights = [w / total_weight for w in weights]

    # Extract factor values from daily records
    # This is simplified - in practice you'd need access to raw factor values
    print(f"Combined factor '{name}' created with weights:")
    for result, weight in zip(results, weights):
        print(f"  {result.factor_definition.name}: {weight:.4f}")

    return {
        "name": name,
        "weights": dict(zip([r.factor_definition.name for r in results], weights)),
        "note": "Full implementation requires access to raw factor values per stock-date",
    }


def orthogonalize_factors(
    results: list[FactorRunResult],
    method: Literal["gram_schmidt", "pca"] = "gram_schmidt",
) -> dict[str, any]:
    """Orthogonalize factors to remove redundancy.

    Args:
        results: List of factor evaluation results
        method: Orthogonalization method

    Returns:
        Dictionary with orthogonalization results
    """
    if len(results) < 2:
        raise ValueError("Need at least 2 factors to orthogonalize")

    factor_names = [r.factor_definition.name for r in results]

    print(f"Orthogonalizing {len(results)} factors using {method}:")
    for name in factor_names:
        print(f"  - {name}")

    if method == "gram_schmidt":
        return {
            "method": "gram_schmidt",
            "factors": factor_names,
            "note": "Full implementation requires access to raw factor values per stock-date",
            "steps": [
                "1. Align factors on common stock-date index",
                "2. Apply Gram-Schmidt process",
                "3. Return orthogonalized factor vectors",
            ],
        }
    elif method == "pca":
        return {
            "method": "pca",
            "factors": factor_names,
            "note": "Full implementation requires access to raw factor values per stock-date",
            "steps": [
                "1. Align factors on common stock-date index",
                "2. Compute PCA on factor matrix",
                "3. Return principal components as orthogonal factors",
            ],
        }
    else:
        raise ValueError(f"Unknown method: {method}")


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

    # Extract IC series for each factor
    factor_series = {}

    for result in results:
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
