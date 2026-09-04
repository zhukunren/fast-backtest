"""Factor research workflow automation helpers."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from .contracts import FactorRunResult


@dataclass(frozen=True, slots=True)
class FactorComparison:
    """Comparison between two factor evaluation results."""

    factor_a_name: str
    factor_b_name: str
    horizon: int

    # IC metrics
    ic_diff: float | None
    rank_ic_diff: float | None
    ic_ir_diff: float | None
    rank_ic_ir_diff: float | None

    # Performance metrics
    long_short_diff: float | None
    coverage_diff: float

    # Statistical significance (TODO: implement t-test)
    significant: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "factor_a": self.factor_a_name,
            "factor_b": self.factor_b_name,
            "horizon": self.horizon,
            "ic_diff": self.ic_diff,
            "rank_ic_diff": self.rank_ic_diff,
            "ic_ir_diff": self.ic_ir_diff,
            "rank_ic_ir_diff": self.rank_ic_ir_diff,
            "long_short_diff": self.long_short_diff,
            "coverage_diff": self.coverage_diff,
            "significant": self.significant,
        }


def compare_factor_metrics(
    result_a: FactorRunResult,
    result_b: FactorRunResult,
) -> list[FactorComparison]:
    """Compare metrics between two factor evaluation results.

    Args:
        result_a: First factor result
        result_b: Second factor result

    Returns:
        List of comparisons, one per common horizon
    """
    metrics_a = {m.horizon: m for m in result_a.metrics}
    metrics_b = {m.horizon: m for m in result_b.metrics}

    common_horizons = sorted(set(metrics_a.keys()) & set(metrics_b.keys()))

    comparisons = []
    for horizon in common_horizons:
        ma = metrics_a[horizon]
        mb = metrics_b[horizon]

        comparisons.append(FactorComparison(
            factor_a_name=result_a.factor_definition.name,
            factor_b_name=result_b.factor_definition.name,
            horizon=horizon,
            ic_diff=_safe_diff(ma.mean_ic, mb.mean_ic),
            rank_ic_diff=_safe_diff(ma.mean_rank_ic, mb.mean_rank_ic),
            ic_ir_diff=_safe_diff(ma.ic_ir, mb.ic_ir),
            rank_ic_ir_diff=_safe_diff(ma.rank_ic_ir, mb.rank_ic_ir),
            long_short_diff=_safe_diff(ma.mean_long_short, mb.mean_long_short),
            coverage_diff=float(ma.coverage - mb.coverage),
        ))

    return comparisons


def _safe_diff(a: float | None, b: float | None) -> float | None:
    if a is None or b is None:
        return None
    return float(a - b)


def rank_factors_by_metric(
    results: list[FactorRunResult],
    metric_name: Literal["mean_ic", "rank_ic_ir", "mean_long_short", "coverage"],
    horizon: int | None = None,
) -> list[dict[str, Any]]:
    """Rank factors by a specific metric.

    Args:
        results: List of factor evaluation results
        metric_name: Metric to rank by
        horizon: Specific horizon to use (if None, uses first available)

    Returns:
        List of factors sorted by metric (descending)
    """
    ranked = []

    for result in results:
        if not result.metrics:
            continue

        # Select metric from specified or first horizon
        if horizon is not None:
            metrics_for_horizon = [m for m in result.metrics if m.horizon == horizon]
            if not metrics_for_horizon:
                continue
            metric = metrics_for_horizon[0]
        else:
            metric = result.metrics[0]

        value = getattr(metric, metric_name)
        if value is None:
            continue

        ranked.append({
            "factor_name": result.factor_definition.name,
            "family": result.factor_definition.family,
            "horizon": metric.horizon,
            "metric_name": metric_name,
            "value": value,
            "classification": result.classification,
        })

    # Sort descending (higher is better for IC, IR, long-short, coverage)
    ranked.sort(key=lambda x: x["value"], reverse=True)

    return ranked


def generate_research_report(
    results: list[FactorRunResult],
    *,
    output_path: Path | None = None,
) -> dict[str, Any]:
    """Generate a comprehensive research report from factor results.

    Args:
        results: List of factor evaluation results
        output_path: Optional path to save JSON report

    Returns:
        Report dictionary with summary, rankings, and details
    """
    report = {
        "schema_version": "factor-research-report-v1",
        "total_factors": len(results),
        "classification_counts": {},
        "family_counts": {},
        "rankings": {},
        "factors": [],
    }

    # Count by classification
    for result in results:
        cls = result.classification
        report["classification_counts"][cls] = report["classification_counts"].get(cls, 0) + 1

        family = result.factor_definition.family
        report["family_counts"][family] = report["family_counts"].get(family, 0) + 1

    # Rank by different metrics
    for metric in ["mean_ic", "rank_ic_ir", "mean_long_short", "coverage"]:
        report["rankings"][metric] = rank_factors_by_metric(results, metric)[:10]  # Top 10

    # Add factor details
    for result in results:
        factor_summary = {
            "name": result.factor_definition.name,
            "family": result.factor_definition.family,
            "title": result.factor_definition.title,
            "hypothesis": result.factor_definition.hypothesis,
            "direction": result.factor_definition.direction,
            "classification": result.classification,
            "invalid_reasons": list(result.invalid_reasons),
            "metrics": [m.to_dict() for m in result.metrics],
            "run_contract_hash": result.run_contract_hash,
            "factor_definition_hash": result.factor_definition_hash,
        }
        report["factors"].append(factor_summary)

    # Save if path provided
    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )

    return report


def filter_qualified_factors(
    results: list[FactorRunResult],
    *,
    min_ic: float | None = None,
    min_ic_ir: float | None = None,
    min_coverage: float | None = None,
    classification: str | None = "Passed",
) -> list[FactorRunResult]:
    """Filter factors meeting qualification criteria.

    Args:
        results: List of factor evaluation results
        min_ic: Minimum mean IC threshold
        min_ic_ir: Minimum IC IR threshold
        min_coverage: Minimum coverage threshold
        classification: Required classification (None to skip)

    Returns:
        Filtered list of qualified factors
    """
    qualified = []

    for result in results:
        # Check classification
        if classification and result.classification != classification:
            continue

        # Check metrics (any horizon passing is sufficient)
        passes = False
        for metric in result.metrics:
            passes_metric = True

            if min_ic is not None and (metric.mean_ic is None or metric.mean_ic < min_ic):
                passes_metric = False

            if min_ic_ir is not None and (metric.ic_ir is None or metric.ic_ir < min_ic_ir):
                passes_metric = False

            if min_coverage is not None and metric.coverage < min_coverage:
                passes_metric = False

            if passes_metric:
                passes = True
                break

        if passes:
            qualified.append(result)

    return qualified


def extract_daily_ic_series(
    result: FactorRunResult,
    horizon: int,
) -> list[dict[str, Any]]:
    """Extract daily IC time series for analysis.

    Args:
        result: Factor evaluation result
        horizon: Horizon to extract

    Returns:
        List of daily records for the specified horizon
    """
    return [
        record
        for record in result.daily_records
        if record.get("horizon") == horizon
    ]


def calculate_rolling_ic_stats(
    daily_records: list[dict[str, Any]],
    window: int = 20,
) -> list[dict[str, Any]]:
    """Calculate rolling IC statistics.

    Args:
        daily_records: Daily IC records from extract_daily_ic_series
        window: Rolling window size

    Returns:
        List of rolling statistics
    """
    import numpy as np

    ic_values = [r.get("ic") for r in daily_records if r.get("ic") is not None]

    if len(ic_values) < window:
        return []

    rolling_stats = []
    for i in range(window - 1, len(ic_values)):
        window_ics = ic_values[i - window + 1 : i + 1]

        rolling_stats.append({
            "date": daily_records[i].get("trade_date"),
            "rolling_mean_ic": float(np.mean(window_ics)),
            "rolling_std_ic": float(np.std(window_ics)),
            "rolling_ir": float(np.mean(window_ics) / np.std(window_ics)) if np.std(window_ics) > 0 else None,
        })

    return rolling_stats


__all__ = [
    "FactorComparison",
    "calculate_rolling_ic_stats",
    "compare_factor_metrics",
    "extract_daily_ic_series",
    "filter_qualified_factors",
    "generate_research_report",
    "rank_factors_by_metric",
]
