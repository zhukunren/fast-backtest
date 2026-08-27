"""Benchmark report builders for the V1 panel-native runtime."""
from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

import numpy as np

if __package__:
    from . import benchmark_v1_input_contracts as input_contracts
    from .benchmark_v1_financial_digest import BenchmarkError, compare_financial_snapshots, sha256_file
    from .benchmark_v1_panel_native_worker import _run_worker, code_identity, environment_identity
else:
    import benchmark_v1_input_contracts as input_contracts
    from benchmark_v1_financial_digest import BenchmarkError, compare_financial_snapshots, sha256_file
    from benchmark_v1_panel_native_worker import _run_worker, code_identity, environment_identity

ENGINE_AUDIT_CASE_IDS = ("P1", "P4")
MINI_MAX_WARMUPS = 1
MINI_MAX_PAIRS = 3
MINI_NO_REGRESSION_RATIO_CAP = 1.03
MINI_PERFORMANCE_METRICS = (
    "decision_build_sec",
    "engine_run_sec",
    "kernel_sec",
    "end_to_end_sec",
    "peak_rss_bytes",
)
BOOTSTRAP_SEED = 20260805


def _engine_audit_cases(cases: Sequence[Mapping[str, object]]) -> list[dict[str, object]]:
    by_id = {str(case.get("id")): dict(case) for case in cases}
    if len(by_id) != len(cases) or set(by_id) != set(ENGINE_AUDIT_CASE_IDS):
        raise BenchmarkError(
            "engine audit requires exactly the fixed P1 and P4 cases; "
            f"received={sorted(by_id, key=str.casefold)}"
        )
    return [by_id[case_id] for case_id in ENGINE_AUDIT_CASE_IDS]


def _clean_worktree_identities(
    *,
    baseline_root: Path,
    candidate_root: Path,
) -> tuple[dict[str, object], dict[str, object]]:
    baseline_identity = code_identity(baseline_root)
    candidate_identity = code_identity(candidate_root)
    if baseline_identity["dirty"] or candidate_identity["dirty"]:
        raise BenchmarkError(
            "paired engine audit requires two clean worktrees; "
            f"baseline_dirty={baseline_identity['dirty']} candidate_dirty={candidate_identity['dirty']}"
        )
    if baseline_identity["repo_root"] == candidate_identity["repo_root"]:
        raise BenchmarkError("baseline and candidate must be independent worktrees")
    return baseline_identity, candidate_identity


def _digest_run_record(sample: Mapping[str, object]) -> dict[str, object]:
    return {
        "case": sample.get("case"),
        "digest": sample.get("digest"),
        "digest_manifest": sample.get("digest_manifest"),
    }


def _digest_checks_valid(checks: Sequence[Mapping[str, object]]) -> bool:
    return bool(checks) and all("equal" in check and "first_difference" in check for check in checks)


def _candidate_report(
    *,
    spec_path: Path,
    repo_root: Path,
    panel_path: Path,
    cases: list[dict[str, object]],
    warmups: int,
    repeats: int,
    output_dir: Path,
) -> dict[str, object]:
    identity = code_identity(repo_root)
    samples: list[dict[str, object]] = []
    digest_checks: list[dict[str, object]] = []
    for case in cases:
        case_id = str(case["id"])
        for warmup_index in range(warmups):
            _run_worker(
                repo_root=repo_root,
                spec_path=spec_path,
                case_id=case_id,
                output_dir=output_dir / case_id / f"warmup_{warmup_index + 1:02d}",
                panel_path=panel_path,
            )
        first_manifest: Path | None = None
        for repeat_index in range(repeats):
            sample = _run_worker(
                repo_root=repo_root,
                spec_path=spec_path,
                case_id=case_id,
                output_dir=output_dir / case_id / f"sample_{repeat_index + 1:02d}",
                panel_path=panel_path,
            )
            sample["repeat_index"] = repeat_index + 1
            samples.append(sample)
            manifest = Path(str(sample["digest_manifest"]))
            if first_manifest is None:
                first_manifest = manifest
            else:
                digest_checks.append(compare_financial_snapshots(first_manifest, manifest))
    valid = all(bool(check["equal"]) for check in digest_checks)
    return {
        "schema_version": input_contracts.BENCHMARK_SCHEMA_VERSION,
        "mode": "candidate",
        "formal_eligible": False,
        "acceptance_status": "candidate_only_dirty_worktree" if identity["dirty"] else "candidate_only",
        "valid": valid,
        "code_identity": identity,
        "environment": environment_identity(),
        "spec": str(spec_path),
        "spec_sha256": sha256_file(spec_path),
        "raw_samples": samples,
        "digest_checks": digest_checks,
    }


def _correctness_report(
    *,
    spec_path: Path,
    baseline_root: Path,
    candidate_root: Path,
    panel_path: Path,
    cases: Sequence[Mapping[str, object]],
    output_dir: Path,
) -> dict[str, object]:
    audit_cases = _engine_audit_cases(cases)
    baseline_identity, candidate_identity = _clean_worktree_identities(
        baseline_root=baseline_root,
        candidate_root=candidate_root,
    )
    runs: list[dict[str, object]] = []
    digest_checks: list[dict[str, object]] = []
    for case in audit_cases:
        case_id = str(case["id"])
        baseline = _run_worker(
            repo_root=baseline_root,
            spec_path=spec_path,
            case_id=case_id,
            output_dir=output_dir / case_id / "baseline",
            panel_path=panel_path,
            baseline_legacy_contract=True,
            measure_rss=False,
        )
        candidate = _run_worker(
            repo_root=candidate_root,
            spec_path=spec_path,
            case_id=case_id,
            output_dir=output_dir / case_id / "candidate",
            panel_path=panel_path,
            measure_rss=False,
        )
        comparison = compare_financial_snapshots(
            Path(str(baseline["digest_manifest"])),
            Path(str(candidate["digest_manifest"])),
        )
        runs.append(
            {
                "case": case_id,
                "baseline": _digest_run_record(baseline),
                "candidate": _digest_run_record(candidate),
            }
        )
        digest_checks.append({"case": case_id, **comparison})
    correctness_equal = _digest_checks_valid(digest_checks) and all(bool(check["equal"]) for check in digest_checks)
    valid = _digest_checks_valid(digest_checks)
    return {
        "schema_version": input_contracts.BENCHMARK_SCHEMA_VERSION,
        "mode": "engine_decision_batch_correctness",
        "formal_eligible": False,
        "acceptance_status": "engine_decision_batch_correctness_only",
        "correctness_equal": correctness_equal,
        "performance_no_regression": None,
        "valid": valid,
        "passed": bool(valid and correctness_equal),
        "baseline_identity": baseline_identity,
        "candidate_identity": candidate_identity,
        "spec": str(spec_path),
        "spec_sha256": sha256_file(spec_path),
        "cases": list(ENGINE_AUDIT_CASE_IDS),
        "runs_per_side": 1,
        "runs": runs,
        "digest_checks": digest_checks,
    }


def _mini_metric_value(sample: Mapping[str, object], metric: str) -> object:
    if metric == "peak_rss_bytes":
        return sample.get(metric)
    measurement = sample.get("measurement")
    if not isinstance(measurement, Mapping):
        return None
    return measurement.get(metric)


def _mini_metric_summary(pairs: Sequence[Mapping[str, object]], *, metric: str) -> dict[str, object]:
    ratios: list[float] = []
    invalid_samples: list[dict[str, object]] = []
    for pair in pairs:
        baseline = pair.get("baseline")
        candidate = pair.get("candidate")
        baseline_value = _mini_metric_value(baseline, metric) if isinstance(baseline, Mapping) else None
        candidate_value = _mini_metric_value(candidate, metric) if isinstance(candidate, Mapping) else None
        try:
            baseline_number = float(baseline_value)
            candidate_number = float(candidate_value)
        except (TypeError, ValueError):
            baseline_number = math.nan
            candidate_number = math.nan
        ratio = candidate_number / baseline_number if baseline_number > 0 else math.nan
        if not (
            math.isfinite(baseline_number)
            and math.isfinite(candidate_number)
            and baseline_number > 0
            and candidate_number > 0
            and math.isfinite(ratio)
        ):
            invalid_samples.append(
                {
                    "pair": pair.get("pair"),
                    "baseline": baseline_value,
                    "candidate": candidate_value,
                }
            )
            continue
        ratios.append(float(ratio))
    median_ratio = float(np.median(ratios)) if ratios else None
    maximum_ratio = float(max(ratios)) if ratios else None
    valid = not invalid_samples and bool(ratios) and len(ratios) == len(pairs)
    within_budget = bool(valid and median_ratio is not None and median_ratio <= MINI_NO_REGRESSION_RATIO_CAP)
    return {
        "count": len(ratios),
        "ratios": ratios,
        "median_ratio": median_ratio,
        "max_ratio": maximum_ratio,
        "ratio_cap": MINI_NO_REGRESSION_RATIO_CAP,
        "valid": valid,
        "within_budget": within_budget,
        "invalid_samples": invalid_samples,
    }


def _mini_performance_summary(pairs: Sequence[Mapping[str, object]]) -> dict[str, object]:
    by_case: dict[str, dict[str, object]] = {}
    checks: dict[str, bool] = {}
    for case_id in sorted({str(pair.get("case")) for pair in pairs}, key=str.casefold):
        case_pairs = [pair for pair in pairs if str(pair.get("case")) == case_id]
        case_summary: dict[str, object] = {}
        for metric in MINI_PERFORMANCE_METRICS:
            summary = _mini_metric_summary(case_pairs, metric=metric)
            case_summary[metric] = summary
            checks[f"{case_id}.{metric}.median_ratio_le_{MINI_NO_REGRESSION_RATIO_CAP:.2f}"] = bool(summary["within_budget"])
        by_case[case_id] = case_summary
    valid = bool(pairs) and all(
        bool(summary["count"]) and not bool(summary["invalid_samples"]) and int(summary["count"]) == len([pair for pair in pairs if str(pair.get("case")) == case_id])
        for case_id, case_summary in by_case.items()
        for summary in case_summary.values()
    )
    return {
        "protocol": {
            "warmups_max": MINI_MAX_WARMUPS,
            "pairs_max": MINI_MAX_PAIRS,
            "alternating_order": True,
            "bootstrap_used": False,
        },
        "budget": {
            "source": "formal_protocol_per_case_no_regression_cap",
            "ratio_cap": MINI_NO_REGRESSION_RATIO_CAP,
            "metrics": list(MINI_PERFORMANCE_METRICS),
        },
        "by_case": by_case,
        "checks": checks,
        "valid": valid,
        "passed": bool(valid and checks and all(checks.values())),
    }


def _mini_report(
    *,
    spec_path: Path,
    baseline_root: Path,
    candidate_root: Path,
    panel_path: Path,
    cases: Sequence[Mapping[str, object]],
    warmups: int,
    pair_count: int,
    output_dir: Path,
) -> dict[str, object]:
    if not 0 <= warmups <= MINI_MAX_WARMUPS:
        raise BenchmarkError(f"mini performance warmups must be between 0 and {MINI_MAX_WARMUPS}")
    if not 1 <= pair_count <= MINI_MAX_PAIRS:
        raise BenchmarkError(f"mini performance pairs must be between 1 and {MINI_MAX_PAIRS}")
    audit_cases = _engine_audit_cases(cases)
    baseline_identity, candidate_identity = _clean_worktree_identities(
        baseline_root=baseline_root,
        candidate_root=candidate_root,
    )
    pairs: list[dict[str, object]] = []
    digest_checks: list[dict[str, object]] = []
    for case in audit_cases:
        case_id = str(case["id"])
        for side, repo_root in (("baseline", baseline_root), ("candidate", candidate_root)):
            for warmup_index in range(warmups):
                _run_worker(
                    repo_root=repo_root,
                    spec_path=spec_path,
                    case_id=case_id,
                    output_dir=output_dir / case_id / f"warmup_{side}_{warmup_index + 1:02d}",
                    panel_path=panel_path,
                    baseline_legacy_contract=side == "baseline",
                    measure_rss=True,
                )
        for pair_index in range(1, pair_count + 1):
            order = (("baseline", baseline_root), ("candidate", candidate_root)) if pair_index % 2 == 1 else (("candidate", candidate_root), ("baseline", baseline_root))
            samples: dict[str, dict[str, object]] = {}
            for side, repo_root in order:
                samples[side] = _run_worker(
                    repo_root=repo_root,
                    spec_path=spec_path,
                    case_id=case_id,
                    output_dir=output_dir / case_id / f"pair_{pair_index:02d}_{side}",
                    panel_path=panel_path,
                    baseline_legacy_contract=side == "baseline",
                    measure_rss=True,
                )
            comparison = compare_financial_snapshots(
                Path(str(samples["baseline"]["digest_manifest"])),
                Path(str(samples["candidate"]["digest_manifest"])),
            )
            digest_checks.append({"case": case_id, "pair": pair_index, **comparison})
            pairs.append(
                {
                    "case": case_id,
                    "pair": pair_index,
                    "order": [side for side, _repo in order],
                    "baseline": samples["baseline"],
                    "candidate": samples["candidate"],
                }
            )
    correctness_equal = _digest_checks_valid(digest_checks) and all(bool(check["equal"]) for check in digest_checks)
    performance = _mini_performance_summary(pairs) if correctness_equal else None
    performance_no_regression = bool(performance is not None and performance["passed"])
    valid = _digest_checks_valid(digest_checks) and bool(performance is not None and performance["valid"])
    return {
        "schema_version": input_contracts.BENCHMARK_SCHEMA_VERSION,
        "mode": "engine_decision_batch_mini_performance",
        "formal_eligible": False,
        "acceptance_status": "engine_decision_batch_mini_no_regression",
        "correctness_equal": correctness_equal,
        "performance_no_regression": performance_no_regression,
        "valid": valid,
        "passed": bool(valid and correctness_equal and performance_no_regression),
        "baseline_identity": baseline_identity,
        "candidate_identity": candidate_identity,
        "spec": str(spec_path),
        "spec_sha256": sha256_file(spec_path),
        "cases": list(ENGINE_AUDIT_CASE_IDS),
        "warmups_per_side": warmups,
        "pair_count": pair_count,
        "raw_pairs": pairs,
        "digest_checks": digest_checks,
        "performance": performance,
    }


def _ratios(values: Iterable[tuple[float, float]]) -> list[float]:
    return [candidate / baseline for baseline, candidate in values if baseline > 0 and candidate >= 0]


def _ratio_stats(values: Sequence[float], *, seed: int = BOOTSTRAP_SEED) -> dict[str, object]:
    clean = np.asarray([float(value) for value in values if value > 0 and math.isfinite(value)], dtype=np.float64)
    if len(clean) == 0:
        return {"count": 0, "geometric_mean": None, "median": None, "upper_95": None}
    logs = np.log(clean)
    rng = np.random.default_rng(seed)
    sampled = rng.choice(logs, size=(10_000, len(logs)), replace=True).mean(axis=1)
    return {
        "count": int(len(clean)),
        "geometric_mean": float(np.exp(logs.mean())),
        "median": float(np.median(clean)),
        "upper_95": float(np.exp(np.quantile(sampled, 0.95))),
    }


def _paired_summary(pairs: Sequence[Mapping[str, object]]) -> dict[str, object]:
    metrics = (
        "panel_load_sec",
        "decision_build_sec",
        "engine_run_sec",
        "projection_sec",
        "artifact_write_sec",
        "kernel_sec",
        "end_to_end_sec",
        "process_cpu_sec",
        "peak_rss_bytes",
    )
    by_case: dict[str, dict[str, object]] = {}
    for case_id in sorted({str(pair["case"]) for pair in pairs}, key=str.casefold):
        case_pairs = [pair for pair in pairs if str(pair["case"]) == case_id]
        by_case[case_id] = {}
        for metric in metrics:
            values: list[tuple[float, float]] = []
            for pair in case_pairs:
                baseline = pair["baseline"]
                candidate = pair["candidate"]
                if not isinstance(baseline, dict) or not isinstance(candidate, dict):
                    continue
                if metric == "peak_rss_bytes":
                    left = float(baseline.get(metric, 0.0))
                    right = float(candidate.get(metric, 0.0))
                else:
                    left = float(baseline["measurement"].get(metric, 0.0))  # type: ignore[index]
                    right = float(candidate["measurement"].get(metric, 0.0))  # type: ignore[index]
                values.append((left, right))
            by_case[case_id][metric] = _ratio_stats(_ratios(values))

    def aggregate(case_ids: set[str], metric: str) -> dict[str, object]:
        values: list[float] = []
        for pair in pairs:
            if str(pair["case"]) not in case_ids:
                continue
            baseline = pair["baseline"]
            candidate = pair["candidate"]
            if metric == "peak_rss_bytes":
                left = float(baseline[metric])  # type: ignore[index]
                right = float(candidate[metric])  # type: ignore[index]
            else:
                left = float(baseline["measurement"][metric])  # type: ignore[index]
                right = float(candidate["measurement"][metric])  # type: ignore[index]
            if left > 0 and right >= 0:
                values.append(right / left)
        return _ratio_stats(values)

    aggregates = {
        "P1_P4_decision_build": aggregate({"P1", "P2", "P3", "P4"}, "decision_build_sec"),
        "P1_P4_kernel": aggregate({"P1", "P2", "P3", "P4"}, "kernel_sec"),
        "P2_P5_peak_rss": aggregate({"P2", "P3", "P4", "P5"}, "peak_rss_bytes"),
        "P5_end_to_end": aggregate({"P5"}, "end_to_end_sec"),
    }
    checks = {
        "decision_build_upper_95_le_0_80": (aggregates["P1_P4_decision_build"]["upper_95"] or math.inf) <= 0.80,
        "kernel_upper_95_le_0_85": (aggregates["P1_P4_kernel"]["upper_95"] or math.inf) <= 0.85,
        "peak_rss_upper_95_le_0_90": (aggregates["P2_P5_peak_rss"]["upper_95"] or math.inf) <= 0.90,
        "p5_end_to_end_upper_95_le_0_95": (aggregates["P5_end_to_end"]["upper_95"] or math.inf) <= 0.95,
    }
    individual_ok = True
    for case_summary in by_case.values():
        for metric in ("decision_build_sec", "kernel_sec", "end_to_end_sec", "peak_rss_bytes"):
            median = case_summary[metric]["median"]  # type: ignore[index]
            if median is not None and float(median) > 1.03:
                individual_ok = False
    checks["all_single_case_wall_rss_medians_le_1_03"] = individual_ok
    return {"by_case": by_case, "aggregates": aggregates, "checks": checks, "passed": all(checks.values())}


def _paired_report(
    *,
    spec_path: Path,
    baseline_root: Path,
    candidate_root: Path,
    panel_path: Path,
    cases: list[dict[str, object]],
    warmups: int,
    pair_count: int,
    output_dir: Path,
) -> dict[str, object]:
    baseline_identity = code_identity(baseline_root)
    candidate_identity = code_identity(candidate_root)
    if baseline_identity["dirty"] or candidate_identity["dirty"]:
        raise BenchmarkError(
            "formal paired A/B requires two clean worktrees; "
            f"baseline_dirty={baseline_identity['dirty']} candidate_dirty={candidate_identity['dirty']}"
        )
    if baseline_identity["repo_root"] == candidate_identity["repo_root"]:
        raise BenchmarkError("baseline and candidate must be independent worktrees")
    pairs: list[dict[str, object]] = []
    digest_checks: list[dict[str, object]] = []
    for case in cases:
        case_id = str(case["id"])
        for side, repo_root in (("baseline", baseline_root), ("candidate", candidate_root)):
            for warmup_index in range(warmups):
                _run_worker(
                    repo_root=repo_root,
                    spec_path=spec_path,
                    case_id=case_id,
                    output_dir=output_dir / case_id / f"warmup_{side}_{warmup_index + 1:02d}",
                    panel_path=panel_path,
                    baseline_legacy_contract=side == "baseline",
                )
        for pair_index in range(1, pair_count + 1):
            order = (("baseline", baseline_root), ("candidate", candidate_root)) if pair_index % 2 == 1 else (("candidate", candidate_root), ("baseline", baseline_root))
            samples: dict[str, dict[str, object]] = {}
            for side, repo_root in order:
                samples[side] = _run_worker(
                    repo_root=repo_root,
                    spec_path=spec_path,
                    case_id=case_id,
                    output_dir=output_dir / case_id / f"pair_{pair_index:02d}_{side}",
                    panel_path=panel_path,
                    baseline_legacy_contract=side == "baseline",
                )
            comparison = compare_financial_snapshots(
                Path(str(samples["baseline"]["digest_manifest"])),
                Path(str(samples["candidate"]["digest_manifest"])),
            )
            digest_checks.append({"case": case_id, "pair": pair_index, **comparison})
            pairs.append(
                {
                    "case": case_id,
                    "pair": pair_index,
                    "order": [side for side, _repo in order],
                    "baseline": samples["baseline"],
                    "candidate": samples["candidate"],
                }
            )
    digest_equal = all(bool(check["equal"]) for check in digest_checks)
    performance = _paired_summary(pairs) if digest_equal else None
    return {
        "schema_version": input_contracts.BENCHMARK_SCHEMA_VERSION,
        "mode": "formal_paired_ab",
        "formal_eligible": True,
        "valid": digest_equal,
        "passed": bool(digest_equal and performance and performance["passed"]),
        "baseline_identity": baseline_identity,
        "candidate_identity": candidate_identity,
        "environment": environment_identity(),
        "spec": str(spec_path),
        "spec_sha256": sha256_file(spec_path),
        "warmups_per_side": warmups,
        "pair_count": pair_count,
        "raw_pairs": pairs,
        "digest_checks": digest_checks,
        "performance": performance,
    }
