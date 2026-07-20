"""Cross-release logical-stage comparisons for the V1 D4 protocol."""
from __future__ import annotations

import argparse
import math

try:
    from tools.v1_d4_statistics import (
        median_order_statistic_ci,
        paired_ratio_summary,
        sample_summary,
        time_comparison,
    )
except ModuleNotFoundError:
    from v1_d4_statistics import (  # type: ignore[no-redef]
        median_order_statistic_ci,
        paired_ratio_summary,
        sample_summary,
        time_comparison,
    )


def _logical_stage_values(
    samples: list[dict[str, object]],
    name: str,
) -> list[float]:
    values: list[float] = []
    for sample in samples:
        profile = sample.get("profile")
        stages = profile.get("logical_stages_sec") if isinstance(profile, dict) else None
        value = stages.get(name) if isinstance(stages, dict) else None
        if value is not None:
            values.append(float(value))
    return values


def compare_stage_profiles(
    args: argparse.Namespace,
    *,
    engine_id: str,
    baseline_samples: list[dict[str, object]],
    candidate_samples: list[dict[str, object]],
    baseline_artifact_samples: list[dict[str, object]],
    candidate_artifact_samples: list[dict[str, object]],
) -> dict[str, object]:
    baseline_decision = _logical_stage_values(baseline_samples, "decision_build")
    candidate_decision = _logical_stage_values(candidate_samples, "decision_build")
    baseline_engine = _logical_stage_values(baseline_samples, "engine_and_result_projection")
    candidate_engine = _logical_stage_values(candidate_samples, "engine_and_result_projection")
    baseline_artifact = _logical_stage_values(
        baseline_artifact_samples,
        "artifact_projection",
    )
    candidate_artifact = _logical_stage_values(
        candidate_artifact_samples,
        "artifact_projection",
    )
    expected = len(baseline_samples)
    expected_artifacts = len(baseline_artifact_samples)
    comparable = all(
        bool((sample.get("profile") or {}).get("stage_comparable"))
        for sample in baseline_samples + candidate_samples
    )
    performance_values = (
        baseline_decision,
        candidate_decision,
        baseline_engine,
        candidate_engine,
    )
    artifact_complete = (
        len(candidate_artifact_samples) == expected_artifacts
        and len(baseline_artifact) == expected_artifacts
        and len(candidate_artifact) == expected_artifacts
        and all(
            bool((sample.get("profile") or {}).get("artifact_projection_exercised"))
            for sample in baseline_artifact_samples + candidate_artifact_samples
        )
    )
    if not all(len(values) == expected for values in performance_values) or not comparable or not artifact_complete:
        return {
            "ok": False,
            "comparable": False,
            "reason": "one or more releases did not provide complete logical/artifact timings",
        }
    decision = time_comparison(
        baseline_decision,
        candidate_decision,
        tolerance_pct=args.time_tolerance_pct,
    )
    decision_gated = engine_id != "fixed_rebalance"
    decision["gated"] = decision_gated
    if not decision_gated:
        decision["gate_reason"] = (
            "the clean legacy release has no TargetWeightDecision boundary; fixed runner wall is gated"
        )
    baseline_engine_stats = sample_summary(baseline_engine)
    candidate_engine_stats = sample_summary(candidate_engine)
    baseline_engine_median = float(baseline_engine_stats["median"])
    candidate_engine_median = float(candidate_engine_stats["median"])
    allowed_increase = max(baseline_engine_median * 0.10, 0.020)
    engine_deltas = [
        new - old for old, new in zip(baseline_engine, candidate_engine, strict=True)
    ]
    if any(not math.isfinite(value) for value in engine_deltas):
        raise ValueError("D4 paired stage deltas must be finite")
    engine_interval = median_order_statistic_ci(engine_deltas)
    median_increase = candidate_engine_median - baseline_engine_median
    if not bool(engine_interval["available"]):
        engine_status = "inconclusive"
    else:
        lower = float(engine_interval["lower"])
        upper = float(engine_interval["upper"])
        if lower <= allowed_increase <= upper:
            engine_status = "inconclusive"
        elif median_increase <= allowed_increase and upper < allowed_increase:
            engine_status = "passed"
        else:
            engine_status = "failed"
    return {
        "ok": bool((decision["ok"] or not decision_gated) and engine_status == "passed"),
        "comparable": True,
        "decision_build": decision,
        "engine_and_result_projection": {
            "status": engine_status,
            "ok": engine_status == "passed",
            "baseline": baseline_engine_stats,
            "candidate": candidate_engine_stats,
            "median_increase_sec": median_increase,
            "allowed_increase_sec": allowed_increase,
            "paired_delta_median_95pct_ci": engine_interval,
            "paired_ratios": paired_ratio_summary(baseline_engine, candidate_engine),
        },
        "artifact_projection": {
            "exercised": True,
            "baseline": sample_summary(baseline_artifact),
            "candidate": sample_summary(candidate_artifact),
            "paired_ratios": paired_ratio_summary(baseline_artifact, candidate_artifact),
        },
    }


__all__ = ["compare_stage_profiles"]
