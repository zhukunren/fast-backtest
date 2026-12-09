"""Factor research workflow automation helpers."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np
import pandas as pd

from core.research_identity import stable_hash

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

    significant: bool = False
    p_value: float | None = None
    paired_dates: int = 0
    test_method: str = "paired_rank_ic_hac_normal"
    test_status: str = "insufficient_samples"
    hac_lags: int = 0
    paired_mean_rank_ic_diff: float | None = None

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
            "p_value": self.p_value,
            "paired_dates": self.paired_dates,
            "test_method": self.test_method,
            "test_status": self.test_status,
            "hac_lags": self.hac_lags,
            "paired_mean_rank_ic_diff": self.paired_mean_rank_ic_diff,
        }


def _comparison_contract(result: FactorRunResult) -> dict[str, Any]:
    excluded = {
        "config_canonical_hash",
        "feature_graph_hash",
        "custom_kernel_source_hash",
        "horizons",
        "factor_direction",
        "preprocessing",
        "neutralization",
        "read_lookback",
        "label_tail",
        "qualification_horizon",
        "thresholds",
        "comparison",
    }
    return {key: value for key, value in result.run_contract.to_dict().items() if key not in excluded}


def _ordered_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    dated = [(pd.Timestamp(record["trade_date"]).normalize(), dict(record)) for record in records]
    if any(pd.isna(date) for date, _ in dated):
        raise ValueError("daily IC records require valid trade_date values")
    if len({date for date, _ in dated}) != len(dated):
        raise ValueError("daily IC records must have unique dates within one horizon")
    return [
        dict(record, trade_date=date.strftime("%Y-%m-%d")) for date, record in sorted(dated, key=lambda item: item[0])
    ]


def _paired_rank_ic_test(a: FactorRunResult, b: FactorRunResult, horizon: int) -> dict[str, Any]:
    series = []
    for result in (a, b):
        records = extract_daily_ic_series(result, horizon)
        series.append({record["trade_date"]: record.get("rank_ic") for record in records})
    differences = [
        float(series[0][date]) - float(series[1][date])
        for date in sorted(series[0].keys() & series[1].keys())
        if all(value is not None and math.isfinite(float(value)) for value in (series[0][date], series[1][date]))
    ]
    n = len(differences)
    payload = {
        "paired_dates": n,
        "p_value": None,
        "significant": False,
        "test_status": "insufficient_samples",
        "hac_lags": 0,
        "paired_mean_rank_ic_diff": float(np.mean(differences)) if n else None,
    }
    lags = max(horizon - 1, int(4 * (n / 100) ** (2 / 9)))
    if n < max(20, 2 * (lags + 1)):
        return payload
    values = np.asarray(differences, dtype=float)
    mean = float(values.mean())
    centered = values - mean
    # Bartlett/Newey-West covariance accounts for overlapping forward labels.
    long_run_variance = float(centered @ centered / n)
    for lag in range(1, lags + 1):
        long_run_variance += 2 * (1 - lag / (lags + 1)) * float(centered[lag:] @ centered[:-lag] / n)
    payload["hac_lags"] = lags
    if long_run_variance <= np.finfo(float).eps * max(float(values @ values / n), 1e-30):
        payload["test_status"] = "degenerate_variance"
        return payload
    z_score = mean / math.sqrt(long_run_variance / n)
    p_value = math.erfc(abs(z_score) / math.sqrt(2))
    payload.update(p_value=p_value, significant=p_value < 0.05, test_status="computed")
    return payload


def compare_factor_metrics(result_a: FactorRunResult, result_b: FactorRunResult) -> list[FactorComparison]:
    """Compare metrics between two factor evaluation results.

    Args:
        result_a: First factor result
        result_b: Second factor result

    Returns:
        List of comparisons, one per common horizon
    """
    if "Invalid" in {result_a.classification, result_b.classification}:
        raise ValueError("invalid factor results cannot be compared")
    contract_a, contract_b = _comparison_contract(result_a), _comparison_contract(result_b)
    differing = sorted(key for key in contract_a if contract_a[key] != contract_b[key])
    if differing:
        raise ValueError(f"factor comparison contract mismatch: {differing}")
    metrics_a = {m.horizon: m for m in result_a.metrics}
    metrics_b = {m.horizon: m for m in result_b.metrics}

    common_horizons = sorted(set(metrics_a.keys()) & set(metrics_b.keys()))

    comparisons = []
    for horizon in common_horizons:
        ma = metrics_a[horizon]
        mb = metrics_b[horizon]

        comparisons.append(
            FactorComparison(
                factor_a_name=result_a.factor_definition.name,
                factor_b_name=result_b.factor_definition.name,
                horizon=horizon,
                ic_diff=_safe_diff(ma.mean_ic, mb.mean_ic),
                rank_ic_diff=_safe_diff(ma.mean_rank_ic, mb.mean_rank_ic),
                ic_ir_diff=_safe_diff(ma.ic_ir, mb.ic_ir),
                rank_ic_ir_diff=_safe_diff(ma.rank_ic_ir, mb.rank_ic_ir),
                long_short_diff=_safe_diff(ma.mean_long_short, mb.mean_long_short),
                coverage_diff=float(ma.coverage - mb.coverage),
                **_paired_rank_ic_test(result_a, result_b, horizon),
            )
        )

    return comparisons


def _safe_diff(a: float | None, b: float | None) -> float | None:
    if a is None or b is None or not all(math.isfinite(float(value)) for value in (a, b)):
        return None
    return float(a - b)


def rank_factors_by_metric(
    results: list[FactorRunResult],
    metric_name: Literal["mean_ic", "mean_rank_ic", "ic_ir", "rank_ic_ir", "mean_long_short", "coverage"],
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
    if metric_name not in {"mean_ic", "mean_rank_ic", "ic_ir", "rank_ic_ir", "mean_long_short", "coverage"}:
        raise ValueError(f"unsupported ranking metric: {metric_name}")
    eligible = [result for result in results if result.metrics and result.classification != "Invalid"]
    if len({stable_hash(_comparison_contract(result)) for result in eligible}) > 1:
        raise ValueError("ranking requires comparable factor run contracts")
    if horizon is None and eligible:
        common = set.intersection(*({metric.horizon for metric in result.metrics} for result in eligible))
        if not common:
            return []
        horizon = min(common)
    ranked = []

    for result in eligible:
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
        if value is None or not math.isfinite(float(value)):
            continue

        ranked.append(
            {
                "factor_name": result.factor_definition.name,
                "family": result.factor_definition.family,
                "horizon": metric.horizon,
                "metric_name": metric_name,
                "value": value,
                "classification": result.classification,
            }
        )

    # Sort descending (higher is better for IC, IR, long-short, coverage)
    ranked.sort(key=lambda x: (-x["value"], x["factor_name"].casefold(), x["factor_name"]))

    return ranked


def generate_research_report(results: list[FactorRunResult], *, output_path: Path | None = None) -> dict[str, Any]:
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

    groups: dict[str, list[FactorRunResult]] = {}
    for result in results:
        if result.classification != "Invalid":
            groups.setdefault(stable_hash(_comparison_contract(result)), []).append(result)
    metric_names = ("mean_ic", "mean_rank_ic", "ic_ir", "rank_ic_ir", "mean_long_short", "coverage")
    report["comparison_groups"] = []
    for identity, members in sorted(groups.items()):
        horizons = sorted({metric.horizon for result in members for metric in result.metrics})
        report["comparison_groups"].append(
            {
                "comparison_contract_hash": identity,
                "factors": [result.factor_definition.name for result in members],
                "rankings_by_horizon": {
                    str(horizon): {
                        metric: rank_factors_by_metric(members, metric, horizon)[:10] for metric in metric_names
                    }
                    for horizon in horizons
                },
                "comparisons": [
                    comparison.to_dict()
                    for index, result in enumerate(members)
                    for other in members[index + 1 :]
                    for comparison in compare_factor_metrics(result, other)
                ],
            }
        )
    report["rankings"] = {
        metric: rank_factors_by_metric(next(iter(groups.values()), []), metric)[:10] if len(groups) <= 1 else []
        for metric in metric_names
    }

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
        output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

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
        if result.classification == "Invalid" or (classification and result.classification != classification):
            continue

        # Check metrics (any horizon passing is sufficient)
        passes = False
        for metric in result.metrics:
            passes_metric = True

            if min_ic is not None and (
                metric.mean_ic is None or not math.isfinite(metric.mean_ic) or metric.mean_ic < min_ic
            ):
                passes_metric = False

            if min_ic_ir is not None and (
                metric.ic_ir is None or not math.isfinite(metric.ic_ir) or metric.ic_ir < min_ic_ir
            ):
                passes_metric = False

            if min_coverage is not None and (not math.isfinite(metric.coverage) or metric.coverage < min_coverage):
                passes_metric = False

            if passes_metric:
                passes = True
                break

        if passes:
            qualified.append(result)

    return qualified


def extract_daily_ic_series(result: FactorRunResult, horizon: int) -> list[dict[str, Any]]:
    """Extract daily IC time series for analysis.

    Args:
        result: Factor evaluation result
        horizon: Horizon to extract

    Returns:
        List of daily records for the specified horizon
    """
    return _ordered_records([record for record in result.daily_records if record.get("horizon") == horizon])


def calculate_rolling_ic_stats(daily_records: list[dict[str, Any]], window: int = 20) -> list[dict[str, Any]]:
    """Calculate rolling IC statistics.

    Args:
        daily_records: Daily IC records from extract_daily_ic_series
        window: Rolling window size

    Returns:
        List of rolling statistics
    """
    if isinstance(window, bool) or not isinstance(window, int) or window < 2:
        raise ValueError("rolling IC window must be an integer of at least 2")
    if len({record.get("horizon") for record in daily_records}) > 1:
        raise ValueError("rolling IC statistics require one horizon")
    records = _ordered_records(daily_records)

    rolling_stats = []
    for i in range(window - 1, len(records)):
        values = [record.get("ic") for record in records[i - window + 1 : i + 1]]
        valid = all(value is not None and math.isfinite(float(value)) for value in values)
        mean = float(np.mean(values)) if valid else None
        std = float(np.std(values, ddof=1)) if valid else None
        rolling_stats.append(
            {
                "date": records[i]["trade_date"],
                "rolling_mean_ic": mean,
                "rolling_std_ic": std,
                "rolling_ir": mean / std if mean is not None and std is not None and std > 0 else None,
            }
        )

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
