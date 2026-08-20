"""Reproducible candidate and paired A/B benchmark for the V1 panel-native runtime."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import platform
import subprocess
import sys
import time
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

import numpy as np
import psutil

if __package__:
    from . import benchmark_v1_input_contracts as input_contracts
    from .benchmark_v1_financial_digest import (
        BenchmarkError,
        _json_safe,
        _read_json,
        _write_json,
        compare_financial_snapshots,
        sha256_file,
        write_financial_snapshot,
    )
else:
    import benchmark_v1_input_contracts as input_contracts
    from benchmark_v1_financial_digest import (
        BenchmarkError,
        _json_safe,
        _read_json,
        _write_json,
        compare_financial_snapshots,
        sha256_file,
        write_financial_snapshot,
    )


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

BOOTSTRAP_SEED = 20260805
RSS_POLL_INTERVAL_SEC = 0.01
FIXED_ENV_KEYS = (
    "PYTHONHASHSEED",
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
    "NUMBA_NUM_THREADS",
    "PLOTLY_RENDERER",
    "PLOTLY_SHOW",
)


def financial_stages_from_result(
    result: object,
    *,
    include_decision_artifacts: bool = True,
) -> dict[str, object]:
    from backtest.result import CurvePayload

    stages: dict[str, object] = {}
    request = getattr(result, "request", None)
    if request is not None:
        stages["request"] = request
    payload = getattr(result, "payload", None)
    if isinstance(payload, CurvePayload):
        stages["metrics"] = payload.metrics
        stages["equity_curve"] = payload.equity_curve
        if include_decision_artifacts:
            stages["decision"] = payload.decision_artifacts
        stages["execution"] = payload.execution
    else:
        stages["payload"] = payload
    return stages


def _git(args: Sequence[str], *, repo_root: Path, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo_root), *args],
        check=check,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def code_identity(repo_root: Path) -> dict[str, object]:
    repo_root = Path(repo_root).resolve()
    status = _git(["status", "--porcelain=v1", "--untracked-files=all"], repo_root=repo_root).stdout
    commit = _git(["rev-parse", "HEAD"], repo_root=repo_root).stdout.strip()
    tree = _git(["rev-parse", "HEAD^{tree}"], repo_root=repo_root).stdout.strip()
    diff = subprocess.run(
        ["git", "-C", str(repo_root), "diff", "--binary", "HEAD"],
        check=True,
        capture_output=True,
    ).stdout
    identity_hash = hashlib.sha256(diff)
    untracked = [
        line[3:]
        for line in status.splitlines()
        if line.startswith("?? ")
    ]
    for relative in sorted(untracked, key=str.casefold):
        path = repo_root / relative
        identity_hash.update(relative.encode("utf-8"))
        if path.is_file():
            identity_hash.update(bytes.fromhex(sha256_file(path)))
    return {
        "repo_root": str(repo_root),
        "commit": commit,
        "tree": tree,
        "dirty": bool(status.strip()),
        "status_porcelain": status.splitlines(),
        "workspace_identity_sha256": identity_hash.hexdigest(),
    }


def environment_identity() -> dict[str, object]:
    return {
        "executable": sys.executable,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "cpu_physical": psutil.cpu_count(logical=False),
        "cpu_logical": psutil.cpu_count(logical=True),
        "memory_bytes": int(psutil.virtual_memory().total),
        "dependencies": input_contracts._dependency_versions(),
        "environment": {key: os.environ.get(key) for key in FIXED_ENV_KEYS},
    }


def _case_map(spec: Mapping[str, object]) -> dict[str, dict[str, object]]:
    cases = spec.get("cases")
    if not isinstance(cases, list):
        raise BenchmarkError("spec.cases must be a list")
    return {
        str(case["id"]): case
        for case in cases
        if isinstance(case, dict) and case.get("id")
    }


def _selected_cases(spec: Mapping[str, object], raw: str) -> list[dict[str, object]]:
    cases = _case_map(spec)
    requested = [token.strip().upper() for token in str(raw or "").split(",") if token.strip()]
    if not requested:
        requested = list(cases)
    unknown = sorted(set(requested) - set(cases), key=str.casefold)
    if unknown:
        raise BenchmarkError(f"unknown benchmark cases: {unknown}")
    return [cases[case_id] for case_id in requested]


def _fixed_worker_env() -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        {
            "PYTHONHASHSEED": str(BOOTSTRAP_SEED),
            "OMP_NUM_THREADS": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
            "NUMEXPR_NUM_THREADS": "1",
            "NUMBA_NUM_THREADS": "1",
            # P5 must construct the full figure without launching a browser;
            # keep renderer/show settings deterministic for every worker.
            "PLOTLY_RENDERER": "json",
            "PLOTLY_SHOW": "0",
        }
    )
    return env


def _process_tree_rss(root: psutil.Process) -> int:
    processes = [root]
    try:
        processes.extend(root.children(recursive=True))
    except (psutil.AccessDenied, psutil.NoSuchProcess, psutil.ZombieProcess):
        pass
    total = 0
    for process in processes:
        try:
            total += int(process.memory_info().rss)
        except (psutil.AccessDenied, psutil.NoSuchProcess, psutil.ZombieProcess):
            continue
    return total


def _run_worker(
    *,
    repo_root: Path,
    spec_path: Path,
    case_id: str,
    output_dir: Path,
    panel_path: Path,
    baseline_legacy_contract: bool = False,
) -> dict[str, object]:
    output_dir.mkdir(parents=True, exist_ok=True)
    result_path = output_dir / "worker_result.json"
    marker_path = output_dir / "measurement_state.txt"
    command = [
        sys.executable,
        str(Path(__file__).resolve()),
        "worker",
        "--repo-root",
        str(Path(repo_root).resolve()),
        "--spec",
        str(Path(spec_path).resolve()),
        "--case",
        case_id,
        "--panel-path",
        str(Path(panel_path).resolve()),
        "--output-dir",
        str(output_dir.resolve()),
        "--result-json",
        str(result_path.resolve()),
        "--marker",
        str(marker_path.resolve()),
    ]
    if baseline_legacy_contract:
        command.append("--baseline-legacy-contract")
    process = subprocess.Popen(
        command,
        cwd=str(Path(repo_root).resolve()),
        env=_fixed_worker_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    root_process = psutil.Process(process.pid)
    peak_rss = 0
    measurement_seen = False
    while process.poll() is None:
        state = marker_path.read_text(encoding="ascii").strip() if marker_path.is_file() else ""
        if state == "running":
            measurement_seen = True
            peak_rss = max(peak_rss, _process_tree_rss(root_process))
        time.sleep(RSS_POLL_INTERVAL_SEC)
    stdout, stderr = process.communicate()
    if process.returncode != 0:
        raise BenchmarkError(
            f"worker failed case={case_id} repo={repo_root} returncode={process.returncode}\n"
            f"STDOUT:\n{stdout}\nSTDERR:\n{stderr}"
        )
    if not measurement_seen:
        raise BenchmarkError(f"worker never entered measurement interval: case={case_id}")
    result = _read_json(result_path)
    result["peak_rss_bytes"] = peak_rss
    result["worker_stdout"] = stdout.splitlines()
    return result


def _build_case_overrides(case: Mapping[str, object], *, panel_path: Path, output_dir: Path) -> dict[str, object]:
    config = case.get("config")
    if not isinstance(config, dict):
        raise BenchmarkError(f"case {case.get('id')} config must be an object")
    paths = {
        "paths.data_root": str(output_dir),
        "paths.signal_data": str(output_dir / "signal_data"),
        "paths.stock_data": str(output_dir / "stock_data"),
        "paths.trade_data": str(output_dir / "trade_data"),
        "paths.return_date": str(output_dir / "return_date"),
        "paths.return_date_with_returns": str(output_dir / "return_date_with_returns"),
        "paths.net_value_unique_date": str(output_dir / "net_value_unique_date"),
    }
    overrides: dict[str, object] = {
        **paths,
        "strategy.module": case["strategy_module"],
        "backtest.start_time": config["start_time"],
        "backtest.end_time": config["end_time"],
        "backtest.offset_days": config["offset_days"],
        "panel.source": "parquet",
        "panel.path": str(panel_path),
        "portfolio.engine": config["engine"],
        "run.run_mode": "curve",
        "run.quiet": True,
        "run.profile_timing": True,
        "run.compute_metrics": True,
        "run.plot_net_value": bool(config["full_artifacts"]),
        "run.build_topn_trade_segments_report": bool(config["full_artifacts"]),
        "run.clear_outputs": False,
        "run.clear_all_tables": False,
        "diagnostics.enabled": False,
        "diagnostics.multi_start_enabled": False,
    }
    return overrides


def _worker_run(args: argparse.Namespace) -> dict[str, object]:
    repo_root = Path(args.repo_root).resolve()
    if str(repo_root) in sys.path:
        sys.path.remove(str(repo_root))
    sys.path.insert(0, str(repo_root))
    spec_path = Path(args.spec).resolve()
    spec = _read_json(spec_path)
    case = _case_map(spec).get(str(args.case).upper())
    if case is None:
        raise BenchmarkError(f"unknown worker case: {args.case}")
    output_dir = Path(args.output_dir).resolve()
    marker = Path(args.marker).resolve()
    panel_path = Path(args.panel_path).resolve()

    if str(case["id"]) == "P0":
        from app.offline_smoke_service import run_offline_smoke_backtest

        marker.write_text("running", encoding="ascii")
        cpu_started = time.process_time()
        wall_started = time.perf_counter()
        offline = run_offline_smoke_backtest(profile_timing=True)
        result = offline.result
        end_to_end_sec = time.perf_counter() - wall_started
        process_cpu_sec = time.process_time() - cpu_started
        marker.write_text("done", encoding="ascii")
    else:
        from app.backtest_session_service import run_backtest_session
        from config import apply_config_overrides, get_config
        from strategies.api import load_strategy_descriptor

        cfg = apply_config_overrides(
            get_config(reload=True),
            _build_case_overrides(case, panel_path=panel_path, output_dir=output_dir / "artifacts"),
        )
        universe_record = spec["inputs"]["universe"]  # type: ignore[index]
        universe_path = input_contracts._resolve_input_path(
            spec_path,
            universe_record["path"],
        )
        stock_codes = tuple(
            line.strip()
            for line in universe_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
        descriptor = load_strategy_descriptor(str(case["strategy_module"]), reload_module=True)
        marker.write_text("running", encoding="ascii")
        cpu_started = time.process_time()
        wall_started = time.perf_counter()
        session_kwargs = {
            "raw_print": lambda *_args, **_kwargs: None,
            "print_summary": False,
            "stock_code_list": stock_codes,
            "prepared_strategy": descriptor.strategy,
            "prepared_strategy_descriptor": descriptor,
        }
        if not bool(getattr(args, "baseline_legacy_contract", False)):
            session_kwargs["artifact_policy"] = str(case["config"]["artifact_policy"])  # type: ignore[index]
        outcome = run_backtest_session(cfg, **session_kwargs)
        end_to_end_sec = time.perf_counter() - wall_started
        process_cpu_sec = time.process_time() - cpu_started
        marker.write_text("done", encoding="ascii")
        result = outcome.result
        if result is None:
            raise BenchmarkError(f"case {case['id']} completed without RunResult")

    case_config = case.get("config")
    include_decision_artifacts = bool(
        isinstance(case_config, dict) and case_config.get("full_artifacts", False)
    ) or str(case.get("id")) == "P0"
    stages = financial_stages_from_result(
        result,
        include_decision_artifacts=include_decision_artifacts,
    )
    digest = write_financial_snapshot(stages, output_dir / "financial_snapshot")
    timings = {
        str(name): float(value)
        for name, value in sorted(
            getattr(result, "timings_sec", {}).items(),
            key=lambda item: str(item[0]).casefold(),
        )
    }
    decision_build = float(timings.get("decision_build", 0.0))
    engine_run = float(timings.get("engine_run", 0.0))
    measurement = {
        "panel_load_sec": float(
            timings.get(
                "panel_load",
                timings.get("panel_read_price_panel", timings.get("batch_panel_preload_call", 0.0)),
            )
        ),
        "decision_build_sec": decision_build,
        "engine_run_sec": engine_run,
        "projection_sec": float(timings.get("result_projection", 0.0)),
        "artifact_write_sec": float(timings.get("artifact_write", 0.0)),
        "kernel_sec": decision_build + engine_run,
        "end_to_end_sec": float(end_to_end_sec),
        "process_cpu_sec": float(process_cpu_sec),
    }
    payload = {
        "schema_version": input_contracts.BENCHMARK_SCHEMA_VERSION,
        "case": case["id"],
        "measurement": measurement,
        "stage_timings_sec": timings,
        "digest": digest["digest"],
        "digest_manifest": str(output_dir / "financial_snapshot" / "manifest.json"),
        "environment": environment_identity(),
    }
    _write_json(Path(args.result_json), payload)
    return payload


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
            order = (
                (("baseline", baseline_root), ("candidate", candidate_root))
                if pair_index % 2 == 1
                else (("candidate", candidate_root), ("baseline", baseline_root))
            )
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


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    verify = subparsers.add_parser("verify-inputs", help="Verify every fixed input and source hash.")
    verify.add_argument("--spec", default=str(input_contracts.DEFAULT_SPEC))
    verify.add_argument("--panel-path", default="")

    freeze = subparsers.add_parser(
        "freeze-inputs",
        help="Explicitly freeze inputs and update the versioned S0 benchmark spec.",
    )
    freeze.add_argument("--spec", default=str(input_contracts.DEFAULT_SPEC))
    freeze.add_argument("--source-compiled-plan", required=True)
    freeze.add_argument("--panel-path", required=True)

    compare = subparsers.add_parser("compare-digests", help="Compare two canonical digest snapshots.")
    compare.add_argument("--baseline", required=True)
    compare.add_argument("--candidate", required=True)

    candidate = subparsers.add_parser("candidate", help="Run local candidate-only samples.")
    candidate.add_argument("--spec", default=str(input_contracts.DEFAULT_SPEC))
    candidate.add_argument("--repo-root", default=str(ROOT))
    candidate.add_argument("--panel-path", default="")
    candidate.add_argument("--cases", default="P0")
    candidate.add_argument("--warmups", type=int, default=0)
    candidate.add_argument("--repeats", type=int, default=1)
    candidate.add_argument("--output-dir", default="output/tools/v1_panel_native_candidate")
    candidate.add_argument("--json-out", default="")

    paired = subparsers.add_parser("paired", help="Run the formal clean-worktree paired A/B protocol.")
    paired.add_argument("--spec", default=str(input_contracts.DEFAULT_SPEC))
    paired.add_argument("--baseline-worktree", required=True)
    paired.add_argument("--candidate-worktree", required=True)
    paired.add_argument("--panel-path", default="")
    paired.add_argument("--cases", default="P1,P2,P3,P4,P5")
    paired.add_argument("--warmups", type=int, default=3)
    paired.add_argument("--pairs", type=int, default=15)
    paired.add_argument("--output-dir", default="output/tools/v1_panel_native_paired")
    paired.add_argument("--json-out", default="")

    worker = subparsers.add_parser("worker", help=argparse.SUPPRESS)
    worker.add_argument("--repo-root", required=True)
    worker.add_argument("--spec", required=True)
    worker.add_argument("--case", required=True)
    worker.add_argument("--panel-path", required=True)
    worker.add_argument("--output-dir", required=True)
    worker.add_argument("--result-json", required=True)
    worker.add_argument("--marker", required=True)
    worker.add_argument("--baseline-legacy-contract", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "verify-inputs":
            spec_path = input_contracts._spec_path(args.spec)
            report = input_contracts.verify_inputs(
                spec_path,
                panel_path_override=Path(args.panel_path).resolve() if args.panel_path else None,
            )
            print(json.dumps(_json_safe(report), ensure_ascii=True, sort_keys=True))
            return 0 if report["ok"] else 1
        if args.command == "freeze-inputs":
            report = input_contracts.freeze_inputs(
                input_contracts._spec_path(args.spec),
                source_compiled_plan=Path(args.source_compiled_plan),
                panel_path=Path(args.panel_path),
            )
            print(json.dumps(_json_safe(report), ensure_ascii=True, sort_keys=True))
            return 0 if report["ok"] else 1
        if args.command == "compare-digests":
            report = compare_financial_snapshots(Path(args.baseline), Path(args.candidate))
            print(json.dumps(_json_safe(report), ensure_ascii=True, sort_keys=True))
            return 0 if report["equal"] else 1
        if args.command == "worker":
            _worker_run(args)
            return 0

        spec_path = input_contracts._spec_path(args.spec).resolve()
        spec = _read_json(spec_path)
        panel_record = spec["inputs"]["panel"]  # type: ignore[index]
        panel_path = (
            Path(args.panel_path).resolve()
            if args.panel_path
            else input_contracts._resolve_input_path(spec_path, panel_record["path"])
        )
        verified = input_contracts.verify_inputs(spec_path, panel_path_override=panel_path)
        if not verified["ok"]:
            raise BenchmarkError("fixed input verification failed: " + " | ".join(verified["errors"]))
        cases = _selected_cases(spec, args.cases)
        output_dir = Path(args.output_dir)
        if not output_dir.is_absolute():
            output_dir = ROOT / output_dir
        output_dir = output_dir.resolve()
        if args.command == "candidate":
            report = _candidate_report(
                spec_path=spec_path,
                repo_root=Path(args.repo_root),
                panel_path=panel_path,
                cases=cases,
                warmups=max(0, int(args.warmups)),
                repeats=max(1, int(args.repeats)),
                output_dir=output_dir,
            )
        else:
            report = _paired_report(
                spec_path=spec_path,
                baseline_root=Path(args.baseline_worktree),
                candidate_root=Path(args.candidate_worktree),
                panel_path=panel_path,
                cases=cases,
                warmups=max(0, int(args.warmups)),
                pair_count=max(1, int(args.pairs)),
                output_dir=output_dir,
            )
        json_out = Path(args.json_out) if args.json_out else output_dir / "report.json"
        if not json_out.is_absolute():
            json_out = ROOT / json_out
        _write_json(json_out, report)
        print(json.dumps({"ok": True, "report": str(json_out), "mode": report["mode"], "valid": report["valid"]}, ensure_ascii=True, sort_keys=True))
        return 0 if report["valid"] else 1
    except BenchmarkError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=True, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
