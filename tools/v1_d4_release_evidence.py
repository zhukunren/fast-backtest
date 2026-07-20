"""Build paired real-data and rollback evidence for the V1 composable cutover."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import sys

import pandas as pd

try:
    from tools.v1_d4_protocol import (
        compare_release_snapshots,
        load_deviation_ledger,
    )
    from tools.v1_d4_process import release_identity, run_release_probe
    from tools.v1_d4_probe import run_probe, split_csv, strategy_path
    from tools.v1_d4_rollback import run_rollback_drill
    from tools.v1_d4_schedule import (
        FORMAL_INTERNAL_WARMUP_ITERATIONS,
        FORMAL_MEASUREMENT_ITERATIONS,
        FORMAL_RSS_TOLERANCE_PCT,
        FORMAL_TIME_TOLERANCE_PCT,
        collect_artifact_samples,
        collect_engine_samples,
        measurement_iterations_for_engine,
        validate_baseline_identity,
        validate_protocol_args,
    )
    from tools.v1_d4_statistics import (
        rss_comparison as _rss_comparison,
        sample_summary as _sample_summary,
        time_comparison as _time_comparison,
    )
    from tools.v1_d4_stage_evidence import compare_stage_profiles
    from tools.v1_d4_supporting_evidence import load_supporting_evidence
except ModuleNotFoundError:
    from v1_d4_protocol import (  # type: ignore[no-redef]
        compare_release_snapshots,
        load_deviation_ledger,
    )
    from v1_d4_process import release_identity, run_release_probe  # type: ignore[no-redef]
    from v1_d4_probe import run_probe, split_csv, strategy_path  # type: ignore[no-redef]
    from v1_d4_rollback import run_rollback_drill  # type: ignore[no-redef]
    from v1_d4_schedule import (  # type: ignore[no-redef]
        FORMAL_INTERNAL_WARMUP_ITERATIONS,
        FORMAL_MEASUREMENT_ITERATIONS,
        FORMAL_RSS_TOLERANCE_PCT,
        FORMAL_TIME_TOLERANCE_PCT,
        collect_artifact_samples,
        collect_engine_samples,
        measurement_iterations_for_engine,
        validate_baseline_identity,
        validate_protocol_args,
    )
    from v1_d4_statistics import (  # type: ignore[no-redef]
        rss_comparison as _rss_comparison,
        sample_summary as _sample_summary,
        time_comparison as _time_comparison,
    )
    from v1_d4_stage_evidence import compare_stage_profiles  # type: ignore[no-redef]
    from v1_d4_supporting_evidence import load_supporting_evidence  # type: ignore[no-redef]


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
ENGINE_IDS = ("legacy", "slot", "slot_broker", "broker", "fixed_rebalance")
DEFAULT_STRATEGY = "strategy_library/generated/codex_2024_now_ret400_win55_2x2.py"
DEFAULT_STOCK_CODES = tuple(f"300{number:03d}.SZ" for number in range(1, 21))
DEFAULT_BASELINE_COMMIT = "c2c98c0667d89b2b0da27b4fc2830a23728709ae"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_json(payload: object) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _prepare_output_root(path: Path) -> None:
    if path.exists() and (not path.is_dir() or any(path.iterdir())):
        raise ValueError(f"D4 output root must be absent or empty: {path}")
    path.mkdir(parents=True, exist_ok=True)


def _require_new_json_output(path: Path) -> None:
    if path.exists():
        raise ValueError(f"D4 JSON output already exists: {path}")


def _validate_frozen_baseline_commit(args: argparse.Namespace, *, formal: bool) -> None:
    if formal and args.expected_baseline_commit != DEFAULT_BASELINE_COMMIT:
        raise ValueError("formal D4 evidence must use the frozen baseline commit")


def _stage_component_report(
    baseline_samples: list[dict[str, object]],
    candidate_samples: list[dict[str, object]],
    name: str,
) -> dict[str, object]:
    def values(samples: list[dict[str, object]]) -> list[float]:
        result: list[float] = []
        for sample in samples:
            profile = sample.get("profile")
            stages = profile.get("logical_stages_sec") if isinstance(profile, dict) else None
            value = stages.get(name) if isinstance(stages, dict) else None
            if value is None:
                raise ValueError(f"D4 {name} timing is missing from a release sample")
            result.append(float(value))
        return result

    baseline = values(baseline_samples)
    candidate = values(candidate_samples)
    if len(baseline) != len(candidate) or not baseline:
        raise ValueError(f"D4 {name} samples must form non-empty release pairs")
    return {
        "gated": False,
        "baseline": _sample_summary(baseline),
        "candidate": _sample_summary(candidate),
    }


def _run_release_probe(
    args: argparse.Namespace,
    *,
    release_name: str,
    repo_root: Path,
    engine_id: str,
    run_index: int,
    output_root: Path,
    write_artifacts: bool = False,
    measurement_iterations: int | None = None,
) -> dict[str, object]:
    return run_release_probe(
        args,
        script_path=Path(__file__),
        release_name=release_name,
        repo_root=repo_root,
        engine_id=engine_id,
        run_index=run_index,
        output_root=output_root,
        write_artifacts=write_artifacts,
        measurement_iterations=measurement_iterations,
    )


def _stable_release_result(samples: list[dict[str, object]]) -> bool:
    hashes = {
        _sha256_json(sample.get("result"))
        for sample in samples
    }
    return len(hashes) == 1


def _compare_pair(
    args: argparse.Namespace,
    *,
    engine_id: str,
    baseline_samples: list[dict[str, object]],
    candidate_samples: list[dict[str, object]],
    baseline_artifact_samples: list[dict[str, object]],
    candidate_artifact_samples: list[dict[str, object]],
    deviations: tuple[dict[str, object], ...],
) -> dict[str, object]:
    semantic = compare_release_snapshots(
        baseline_samples[0]["result"],
        candidate_samples[0]["result"],
        deviations=deviations,
    )
    all_samples = (
        baseline_samples
        + candidate_samples
        + baseline_artifact_samples
        + candidate_artifact_samples
    )
    input_match = len({_sha256_json(sample.get("input_identity")) for sample in all_samples}) == 1
    baseline_time = [
        float((item.get("profile") or {}).get("runtime_duration_sec", 0.0))
        for item in baseline_samples
    ]
    candidate_time = [
        float((item.get("profile") or {}).get("runtime_duration_sec", 0.0))
        for item in candidate_samples
    ]
    baseline_rss = [float(item["peak_rss_bytes"]) for item in baseline_samples]
    candidate_rss = [float(item["peak_rss_bytes"]) for item in candidate_samples]
    performance = _time_comparison(
        baseline_time,
        candidate_time,
        tolerance_pct=args.time_tolerance_pct,
    )
    rss = _rss_comparison(
        baseline_rss,
        candidate_rss,
        tolerance_pct=args.rss_tolerance_pct,
    )
    stages = compare_stage_profiles(
        args,
        engine_id=engine_id,
        baseline_samples=baseline_samples,
        candidate_samples=candidate_samples,
        baseline_artifact_samples=baseline_artifact_samples,
        candidate_artifact_samples=candidate_artifact_samples,
    )
    stages.update(
        {
            name: _stage_component_report(baseline_samples, candidate_samples, name)
            for name in ("engine_run", "result_projection")
        }
    )
    stable = _stable_release_result(
        baseline_samples + baseline_artifact_samples
    ) and _stable_release_result(candidate_samples + candidate_artifact_samples)
    return {
        "engine_id": engine_id,
        "ok": bool(
            semantic["ok"]
            and input_match
            and performance["ok"]
            and rss["ok"]
            and stages["ok"]
            and stable
        ),
        "semantic": semantic,
        "input_identity_match": input_match,
        "deterministic_within_release": stable,
        "performance": performance,
        "rss": rss,
        "stages": stages,
        "paired_samples": [
            {
                "index": index,
                "run_order": ["baseline", "candidate"] if index % 2 == 0 else ["candidate", "baseline"],
                "baseline_duration_sec": baseline_time[index],
                "candidate_duration_sec": candidate_time[index],
                "baseline_process_duration_sec": float(baseline_samples[index]["duration_sec"]),
                "candidate_process_duration_sec": float(candidate_samples[index]["duration_sec"]),
                "baseline_probe_call_sec": baseline_samples[index]["profile"]["backtest_call_elapsed_sec"],
                "candidate_probe_call_sec": candidate_samples[index]["profile"]["backtest_call_elapsed_sec"],
                "baseline_cpu_affinity": baseline_samples[index]["cpu_affinity"],
                "candidate_cpu_affinity": candidate_samples[index]["cpu_affinity"],
                "baseline_process_priority": baseline_samples[index]["process_priority"],
                "candidate_process_priority": candidate_samples[index]["process_priority"],
                "baseline_idle_wait_sec": baseline_samples[index]["idle_wait_sec"],
                "candidate_idle_wait_sec": candidate_samples[index]["idle_wait_sec"],
                "baseline_launch_cpu_pct": baseline_samples[index]["launch_cpu_pct"],
                "candidate_launch_cpu_pct": candidate_samples[index]["launch_cpu_pct"],
                "baseline_system_cpu": baseline_samples[index]["system_cpu_during_probe"],
                "candidate_system_cpu": candidate_samples[index]["system_cpu_during_probe"],
                "baseline_peak_rss_bytes": int(baseline_rss[index]),
                "candidate_peak_rss_bytes": int(candidate_rss[index]),
            }
            for index in range(len(baseline_samples))
        ],
    }


def run_evidence(args: argparse.Namespace) -> dict[str, object]:
    baseline_repo = Path(args.baseline_repo).resolve()
    candidate_repo = Path(args.candidate_repo).resolve()
    output_root = Path(args.output_root).resolve()
    _prepare_output_root(output_root)
    args.panel_sha256 = _sha256_file(Path(args.panel_path).resolve())
    deviations = load_deviation_ledger(Path(args.deviation_ledger).resolve())
    supporting = load_supporting_evidence(
        web_cache_report=Path(args.web_cache_report),
        topn_report=Path(args.topn_report),
        topn_date=args.topn_date,
    )
    engines = split_csv(args.engines)
    formal = validate_protocol_args(args, engines, supported_engines=ENGINE_IDS)
    _validate_frozen_baseline_commit(args, formal=formal)

    baseline_start_identity = release_identity(baseline_repo)
    validate_baseline_identity(args, baseline_start_identity)

    performance_samples: dict[
        str,
        tuple[list[dict[str, object]], list[dict[str, object]]],
    ] = {}
    candidate_samples_by_engine: dict[str, list[dict[str, object]]] = {}
    for engine_id in engines:
        baseline_samples, candidate_samples = collect_engine_samples(
            args,
            engine_id=engine_id,
            baseline_repo=baseline_repo,
            candidate_repo=candidate_repo,
            output_root=output_root,
            run_probe=_run_release_probe,
        )
        performance_samples[engine_id] = (baseline_samples, candidate_samples)
        candidate_samples_by_engine[engine_id] = candidate_samples

    artifact_samples: dict[
        str,
        tuple[list[dict[str, object]], list[dict[str, object]]],
    ] = {}
    for engine_id in engines:
        artifact_samples[engine_id] = collect_artifact_samples(
            args,
            engine_id=engine_id,
            baseline_repo=baseline_repo,
            candidate_repo=candidate_repo,
            output_root=output_root / "artifact_samples",
            run_probe=_run_release_probe,
        )

    pairs: list[dict[str, object]] = []
    for engine_id in engines:
        baseline_samples, candidate_samples = performance_samples[engine_id]
        baseline_artifacts, candidate_artifacts = artifact_samples[engine_id]
        pairs.append(
            _compare_pair(
                args,
                engine_id=engine_id,
                baseline_samples=baseline_samples,
                candidate_samples=candidate_samples,
                baseline_artifact_samples=baseline_artifacts,
                candidate_artifact_samples=candidate_artifacts,
                deviations=deviations,
            )
        )

    candidate_summary = {
        engine: samples[0]["result"]
        for engine, samples in candidate_samples_by_engine.items()
    }
    rollback = run_rollback_drill(
        args,
        script_path=Path(__file__),
        baseline_repo=baseline_repo,
        output_root=output_root,
        candidate_summary=candidate_summary,
    )
    start_identity = args.start_candidate_identity
    end_identity = release_identity(candidate_repo)
    identity_stable = start_identity == end_identity
    baseline_end_identity = release_identity(baseline_repo)
    baseline_identity_stable = baseline_start_identity == baseline_end_identity
    evidence_ok = bool(
        all(bool(pair["ok"]) for pair in pairs)
        and rollback["ok"]
        and identity_stable
        and baseline_identity_stable
        and supporting["ok"]
    )
    status = "completed" if formal and evidence_ok else "failed"
    if not formal:
        status = "smoke_only"
    protocol = {
        "formal": formal,
        "engines": list(engines),
        "repeat": args.repeat,
        "measurement_iterations_per_sample": {
            engine: measurement_iterations_for_engine(args.measurement_iterations, engine)
            for engine in engines
        },
        "internal_warmup_iterations_per_sample": args.internal_warmup_iterations,
        "warmup_runs_per_release": args.warmup_runs,
        "artifact_samples_per_release": args.artifact_repeat,
        "pair_order": "alternating baseline-candidate / candidate-baseline",
        "cpu_affinity_index": args.cpu_affinity_index,
        "process_priority": "above_normal",
        "max_system_cpu_pct_at_launch": args.max_system_cpu_pct,
        "system_cpu_sampling": "100ms; valid mean<=35%, p95<=50%; invalid pair retained and retried",
        "idle_wait_timeout_sec": args.idle_wait_timeout_sec,
        "thread_environment": "OMP/MKL/OpenBLAS/NumExpr=1; PYTHONHASHSEED=0",
        "wall_clock_scope": "RunResult.duration_sec; artifact projection is measured separately",
        "time_tolerance_pct": args.time_tolerance_pct,
        "rss_tolerance_pct": args.rss_tolerance_pct,
        "start_date": args.start_date,
        "end_date": args.end_date,
        "stock_codes": list(split_csv(args.stock_codes)),
        "strategy": args.strategy,
        "strategy_sha256": _sha256_file(strategy_path(candidate_repo, args.strategy)),
        "panel_path": str(Path(args.panel_path).resolve()),
        "panel_sha256": args.panel_sha256,
        "trade_calendar_source": "sorted unique trade_date values from the hashed input panel",
        "deviation_ledger": str(Path(args.deviation_ledger).resolve()),
        "deviation_ledger_sha256": _sha256_file(Path(args.deviation_ledger).resolve()),
        "paired_ci_method": "exact binomial order-statistic interval for paired median",
    }
    protocol["sha256"] = _sha256_json(protocol)
    return {
        "schema_version": 2,
        "status": status,
        "evidence_ok": evidence_ok,
        "generated_at": _utc_now(),
        "baseline_release": baseline_end_identity,
        "baseline_identity_stable": baseline_identity_stable,
        "candidate_release": end_identity,
        "candidate_identity_stable": identity_stable,
        "environment": {
            "python": platform.python_version(),
            "pandas": pd.__version__,
            "platform": platform.platform(),
        },
        "protocol": protocol,
        "engine_pairs": pairs,
        "supporting_evidence": supporting,
        "rollback_drill": rollback,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-repo", default="output/worktrees/v1_d4_baseline_c2c98c0")
    parser.add_argument("--expected-baseline-commit", default=DEFAULT_BASELINE_COMMIT)
    parser.add_argument("--candidate-repo", default=".")
    parser.add_argument("--engines", default=",".join(ENGINE_IDS))
    parser.add_argument("--repeat", type=int, default=32)
    parser.add_argument("--measurement-iterations", type=int, default=FORMAL_MEASUREMENT_ITERATIONS)
    parser.add_argument(
        "--internal-warmup-iterations",
        type=int,
        default=FORMAL_INTERNAL_WARMUP_ITERATIONS,
    )
    parser.add_argument("--warmup-runs", type=int, default=1)
    parser.add_argument("--artifact-repeat", type=int, default=3)
    parser.add_argument("--cpu-affinity-index", type=int, default=2)
    parser.add_argument("--max-system-cpu-pct", type=float, default=20.0)
    parser.add_argument("--idle-wait-timeout-sec", type=float, default=600.0)
    parser.add_argument("--exploratory", action="store_true")
    parser.add_argument("--strategy", default=DEFAULT_STRATEGY)
    parser.add_argument("--stock-codes", default=",".join(DEFAULT_STOCK_CODES))
    parser.add_argument("--fixed-weights", default=json.dumps({code: 0.05 for code in DEFAULT_STOCK_CODES}))
    parser.add_argument("--start-date", default="20240102")
    parser.add_argument("--end-date", default="20251231")
    parser.add_argument("--panel-path", default="data/panel_cache/stock_daily.parquet")
    parser.add_argument("--topn-report", default="output/tools/v1_d4/topn_slice_2025-05-16.json")
    parser.add_argument("--topn-date", default="2025-05-16")
    parser.add_argument("--web-cache-report", default="output/tools/web_cache_rebuild/final.json")
    parser.add_argument(
        "--deviation-ledger",
        default="docs/architecture/V1_D4_DEVIATION_LEDGER_2026-07-15.json",
    )
    parser.add_argument(
        "--time-tolerance-pct",
        type=float,
        default=FORMAL_TIME_TOLERANCE_PCT,
    )
    parser.add_argument(
        "--rss-tolerance-pct",
        type=float,
        default=FORMAL_RSS_TOLERANCE_PCT,
    )
    parser.add_argument("--output-root", default="output/tools/v1_d4/release_evidence")
    parser.add_argument("--json-out", default="output/tools/v1_d4/release_evidence.json")
    parser.add_argument("--probe", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--write-artifacts", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--repo-root", default="", help=argparse.SUPPRESS)
    parser.add_argument("--release-name", default="", help=argparse.SUPPRESS)
    parser.add_argument("--engine", default="", help=argparse.SUPPRESS)
    parser.add_argument("--panel-sha256", default="", help=argparse.SUPPRESS)
    parser.add_argument("--probe-output", default="", help=argparse.SUPPRESS)
    parser.add_argument("--run-output-root", default="", help=argparse.SUPPRESS)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    if args.probe:
        return run_probe(args)
    output = Path(args.json_out).resolve()
    _require_new_json_output(output)
    args.start_candidate_identity = release_identity(Path(args.candidate_repo).resolve())
    payload = run_evidence(args)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")
    print(
        f"[{'OK' if payload['status'] in {'completed', 'smoke_only'} else 'FAIL'}] "
        f"V1 D4 release evidence status={payload['status']} output={output}"
    )
    return 0 if payload["status"] in {"completed", "smoke_only"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
