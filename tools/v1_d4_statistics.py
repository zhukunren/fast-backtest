"""Fail-closed paired statistics for the V1 D4 release protocol."""
from __future__ import annotations

import math
import statistics


def sample_summary(samples: list[float]) -> dict[str, float | int]:
    values = [float(value) for value in samples]
    if not values or any(not math.isfinite(value) or value <= 0.0 for value in values):
        raise ValueError("D4 performance samples must be finite positive values")
    ordered = sorted(values)
    trimmed = ordered[1:-1] if len(ordered) >= 3 else ordered
    mean = float(statistics.fmean(values))
    stdev = float(statistics.stdev(values)) if len(values) >= 2 else 0.0
    return {
        "count": len(values),
        "median": float(statistics.median(values)),
        "mean": mean,
        "trimmed_mean": float(statistics.fmean(trimmed)),
        "stdev": stdev,
        "coefficient_of_variation": stdev / mean if mean else 0.0,
        "minimum": ordered[0],
        "maximum": ordered[-1],
    }


def median_order_statistic_ci(samples: list[float]) -> dict[str, object]:
    ordered = sorted(float(value) for value in samples)
    if not ordered or any(not math.isfinite(value) for value in ordered):
        raise ValueError("D4 paired statistics must be finite and non-empty")
    count = len(ordered)
    selected_k = 0
    coverage = 0.0
    for k in range(1, count // 2 + 1):
        tail = sum(math.comb(count, index) for index in range(k)) / (2**count)
        candidate_coverage = 1.0 - 2.0 * tail
        if candidate_coverage < 0.95:
            break
        selected_k = k
        coverage = candidate_coverage
    if selected_k == 0:
        return {
            "available": False,
            "coverage": coverage,
            "method": "exact binomial order-statistic interval for the paired median",
        }
    return {
        "available": True,
        "lower": ordered[selected_k - 1],
        "upper": ordered[-selected_k],
        "coverage": coverage,
        "order_statistic_k": selected_k,
        "method": "exact binomial order-statistic interval for the paired median",
    }


def paired_ratio_summary(
    baseline: list[float],
    candidate: list[float],
) -> dict[str, object]:
    if len(baseline) != len(candidate) or not baseline:
        raise ValueError("D4 paired samples must be non-empty and have equal lengths")
    ratios = [float(new) / float(old) for old, new in zip(baseline, candidate, strict=True)]
    return {
        "samples": ratios,
        "summary": sample_summary(ratios),
        "median_ratio_95pct_ci": median_order_statistic_ci(ratios),
    }


def time_comparison(
    baseline: list[float],
    candidate: list[float],
    *,
    tolerance_pct: float,
) -> dict[str, object]:
    baseline_stats = sample_summary(baseline)
    candidate_stats = sample_summary(candidate)
    paired = paired_ratio_summary(baseline, candidate)
    limit = 1.0 + tolerance_pct / 100.0
    median_ratio = float(candidate_stats["median"]) / float(baseline_stats["median"])
    trimmed_ratio = float(candidate_stats["trimmed_mean"]) / float(
        baseline_stats["trimmed_mean"]
    )
    interval = paired["median_ratio_95pct_ci"]
    if not bool(interval["available"]):
        status = "inconclusive"
    else:
        lower = float(interval["lower"])
        upper = float(interval["upper"])
        if lower <= limit <= upper:
            status = "inconclusive"
        elif median_ratio <= limit and trimmed_ratio <= limit and upper < limit:
            status = "passed"
        else:
            status = "failed"
    return {
        "status": status,
        "ok": status == "passed",
        "tolerance_pct": tolerance_pct,
        "ratio_limit": limit,
        "median_ratio": median_ratio,
        "trimmed_mean_ratio": trimmed_ratio,
        "baseline": baseline_stats,
        "candidate": candidate_stats,
        "paired_ratios": paired,
    }


def rss_comparison(
    baseline: list[float],
    candidate: list[float],
    *,
    tolerance_pct: float,
) -> dict[str, object]:
    baseline_stats = sample_summary(baseline)
    candidate_stats = sample_summary(candidate)
    ratio = float(candidate_stats["median"]) / float(baseline_stats["median"])
    limit = 1.0 + tolerance_pct / 100.0
    paired = paired_ratio_summary(baseline, candidate)
    interval = paired["median_ratio_95pct_ci"]
    if not bool(interval["available"]):
        status = "inconclusive"
    else:
        lower = float(interval["lower"])
        upper = float(interval["upper"])
        if lower <= limit <= upper:
            status = "inconclusive"
        elif ratio <= limit and upper < limit:
            status = "passed"
        else:
            status = "failed"
    return {
        "status": status,
        "ok": status == "passed",
        "tolerance_pct": tolerance_pct,
        "ratio_limit": limit,
        "candidate_ratio": ratio,
        "baseline": baseline_stats,
        "candidate": candidate_stats,
        "sample_max_bytes": int(max(baseline + candidate)),
        "paired_ratios": paired,
    }


__all__ = [
    "median_order_statistic_ci",
    "paired_ratio_summary",
    "rss_comparison",
    "sample_summary",
    "time_comparison",
]
