"""Formal scheduling and identity constraints for V1 D4 evidence."""
from __future__ import annotations

import argparse
from collections.abc import Callable
from pathlib import Path


FORMAL_MIN_PAIRS = 15
FORMAL_MEASUREMENT_ITERATIONS = 3
FORMAL_INTERNAL_WARMUP_ITERATIONS = 1
FORMAL_TIME_TOLERANCE_PCT = 2.0
FORMAL_RSS_TOLERANCE_PCT = 5.0
FORMAL_MAX_PAIR_ATTEMPTS = 10
FORMAL_ENGINE_ITERATION_FLOORS = {
    "legacy": 3,
    "slot": 6,
    "slot_broker": 6,
    "broker": 3,
    "fixed_rebalance": 12,
}


def validate_protocol_args(
    args: argparse.Namespace,
    engines: tuple[str, ...],
    *,
    supported_engines: tuple[str, ...],
) -> bool:
    formal = not bool(args.exploratory)
    _validate_engine_selection(engines, supported_engines=supported_engines, formal=formal)
    _validate_iteration_counts(args, formal=formal)
    _validate_tolerances(args, formal=formal)
    return formal


def _validate_engine_selection(
    engines: tuple[str, ...],
    *,
    supported_engines: tuple[str, ...],
    formal: bool,
) -> None:
    unknown = sorted(set(engines) - set(supported_engines), key=str.casefold)
    if unknown:
        raise ValueError(f"unsupported engines: {unknown}")
    if len(set(engines)) != len(engines):
        raise ValueError("--engines must not contain duplicates")
    if formal and set(engines) != set(supported_engines):
        raise ValueError("formal D4 evidence must cover all five engines")


def _validate_iteration_counts(args: argparse.Namespace, *, formal: bool) -> None:
    if formal and args.repeat < FORMAL_MIN_PAIRS:
        raise ValueError(f"formal D4 evidence requires at least {FORMAL_MIN_PAIRS} pairs")
    if formal and args.warmup_runs < 1:
        raise ValueError("formal D4 evidence requires at least one discarded warmup per release")
    if formal and args.measurement_iterations < FORMAL_MEASUREMENT_ITERATIONS:
        raise ValueError("formal D4 evidence requires at least three iterations per paired sample")
    if formal and args.internal_warmup_iterations < FORMAL_INTERNAL_WARMUP_ITERATIONS:
        raise ValueError("formal D4 evidence requires an in-process warmup per sample")
    if formal and args.artifact_repeat < 3:
        raise ValueError("formal D4 evidence requires at least three artifact samples per release")
    if min(
        args.repeat,
        args.measurement_iterations,
        args.internal_warmup_iterations,
        args.artifact_repeat,
    ) < 1:
        raise ValueError("repeat/iterations must be positive and warmup-runs must be non-negative")
    if args.warmup_runs < 0:
        raise ValueError("warmup-runs must be non-negative")


def _validate_tolerances(args: argparse.Namespace, *, formal: bool) -> None:
    if args.time_tolerance_pct <= 0 or args.rss_tolerance_pct <= 0:
        raise ValueError("D4 tolerances must be positive")
    if formal and args.time_tolerance_pct > FORMAL_TIME_TOLERANCE_PCT:
        raise ValueError("formal D4 wall/stage tolerance cannot exceed 2%")
    if formal and args.rss_tolerance_pct > FORMAL_RSS_TOLERANCE_PCT:
        raise ValueError("formal D4 RSS tolerance cannot exceed 5%")
    if args.max_system_cpu_pct <= 0 or args.idle_wait_timeout_sec <= 0:
        raise ValueError("D4 idle-load controls must be positive")
    if formal and args.max_system_cpu_pct > 20.0:
        raise ValueError("formal D4 launch CPU threshold cannot exceed 20%")
    if formal and args.cpu_affinity_index is None:
        raise ValueError("formal D4 evidence requires one shared logical CPU")


def validate_baseline_identity(
    args: argparse.Namespace,
    identity: dict[str, object],
) -> None:
    if identity["dirty"]:
        raise ValueError("D4 baseline release must have a clean worktree")
    if identity["commit"] != args.expected_baseline_commit:
        raise ValueError("D4 baseline release commit does not match the frozen baseline")


def collect_engine_samples(
    args: argparse.Namespace,
    *,
    engine_id: str,
    baseline_repo: Path,
    candidate_repo: Path,
    output_root: Path,
    run_probe: Callable[..., dict[str, object]],
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    for warmup_index in range(args.warmup_runs):
        for release_name, repo_root in (("baseline", baseline_repo), ("candidate", candidate_repo)):
            run_probe(
                args,
                release_name=release_name,
                repo_root=repo_root,
                engine_id=engine_id,
                run_index=-(warmup_index + 1),
                output_root=output_root,
            )
    by_release: dict[str, list[dict[str, object]]] = {"baseline": [], "candidate": []}
    for index in range(args.repeat):
        run_order = (
            (("baseline", baseline_repo), ("candidate", candidate_repo))
            if index % 2 == 0
            else (("candidate", candidate_repo), ("baseline", baseline_repo))
        )
        for attempt in range(FORMAL_MAX_PAIR_ATTEMPTS):
            attempt_root = (
                output_root
                if attempt == 0
                else output_root
                / "environment_retries"
                / f"{engine_id}_{index:02d}_{attempt:02d}"
            )
            pair = {
                release_name: run_probe(
                    args,
                    release_name=release_name,
                    repo_root=repo_root,
                    engine_id=engine_id,
                    run_index=index,
                    output_root=attempt_root,
                )
                for release_name, repo_root in run_order
            }
            if all(bool(sample.get("measurement_environment_valid")) for sample in pair.values()):
                for sample in pair.values():
                    summary = sample.get("system_cpu_during_probe")
                    if isinstance(summary, dict):
                        summary["pair_attempt"] = attempt + 1
                by_release["baseline"].append(pair["baseline"])
                by_release["candidate"].append(pair["candidate"])
                break
        else:
            raise RuntimeError(
                f"D4 {engine_id} pair {index} exceeded {FORMAL_MAX_PAIR_ATTEMPTS} "
                "measurement-environment attempts"
            )
    return by_release["baseline"], by_release["candidate"]


def collect_artifact_samples(
    args: argparse.Namespace,
    *,
    engine_id: str,
    baseline_repo: Path,
    candidate_repo: Path,
    output_root: Path,
    run_probe: Callable[..., dict[str, object]],
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    by_release: dict[str, list[dict[str, object]]] = {"baseline": [], "candidate": []}
    for index in range(args.artifact_repeat):
        run_order = (
            (("baseline", baseline_repo), ("candidate", candidate_repo))
            if index % 2 == 0
            else (("candidate", candidate_repo), ("baseline", baseline_repo))
        )
        for release_name, repo_root in run_order:
            by_release[release_name].append(
                run_probe(
                    args,
                    release_name=release_name,
                    repo_root=repo_root,
                    engine_id=engine_id,
                    run_index=index,
                    output_root=output_root,
                    write_artifacts=True,
                    measurement_iterations=1,
                )
            )
    return by_release["baseline"], by_release["candidate"]


def measurement_iterations_for_engine(base_iterations: int, engine_id: str) -> int:
    return max(int(base_iterations), int(FORMAL_ENGINE_ITERATION_FLOORS.get(engine_id, 0)))


__all__ = [
    "FORMAL_MIN_PAIRS",
    "FORMAL_MEASUREMENT_ITERATIONS",
    "FORMAL_INTERNAL_WARMUP_ITERATIONS",
    "FORMAL_MAX_PAIR_ATTEMPTS",
    "FORMAL_RSS_TOLERANCE_PCT",
    "FORMAL_TIME_TOLERANCE_PCT",
    "collect_artifact_samples",
    "collect_engine_samples",
    "measurement_iterations_for_engine",
    "validate_baseline_identity",
    "validate_protocol_args",
]
