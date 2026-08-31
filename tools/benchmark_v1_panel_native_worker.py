"""Shared worker and input helpers for the V1 panel-native benchmark."""
from __future__ import annotations

import argparse
import hashlib
import os
import platform
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from pathlib import Path

import psutil

if __package__:
    from . import benchmark_v1_input_contracts as input_contracts
    from .benchmark_v1_financial_digest import BenchmarkError, _read_json, _write_json, sha256_file, write_financial_snapshot
else:
    import benchmark_v1_input_contracts as input_contracts
    from benchmark_v1_financial_digest import BenchmarkError, _read_json, _write_json, sha256_file, write_financial_snapshot

ROOT = Path(__file__).resolve().parents[1]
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
_APPLICATION_MODULE_PREFIXES = (
    "app",
    "backtest",
    "config",
    "core",
    "data",
    "factor_library",
    "factor_runtime",
    "quant_runtime",
    "runtime_lifecycle",
    "strategies",
    "strategy_library",
    "trading",
)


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
    untracked = [line[3:] for line in status.splitlines() if line.startswith("?? ")]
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
    return {str(case["id"]): case for case in cases if isinstance(case, dict) and case.get("id")}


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


def financial_stages_from_result(result: object, *, include_decision_artifacts: bool = True) -> dict[str, object]:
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
    return {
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


def _worker_command(
    *,
    repo_root: Path,
    spec_path: Path,
    case_id: str,
    output_dir: Path,
    panel_path: Path,
    baseline_legacy_contract: bool,
) -> list[str]:
    result_path = output_dir / "worker_result.json"
    marker_path = output_dir / "measurement_state.txt"
    repo_entrypoint = Path(repo_root).resolve() / "tools" / "benchmark_v1_panel_native.py"
    entrypoint = (
        repo_entrypoint
        if repo_entrypoint.is_file()
        else Path(__file__).resolve().with_name("benchmark_v1_panel_native.py")
    )
    command = [
        sys.executable,
        str(entrypoint),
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
    return command


def _run_worker(
    *,
    repo_root: Path,
    spec_path: Path,
    case_id: str,
    output_dir: Path,
    panel_path: Path,
    baseline_legacy_contract: bool = False,
    measure_rss: bool = True,
) -> dict[str, object]:
    output_dir.mkdir(parents=True, exist_ok=True)
    result_path = output_dir / "worker_result.json"
    marker_path = output_dir / "measurement_state.txt"
    command = _worker_command(
        repo_root=repo_root,
        spec_path=spec_path,
        case_id=case_id,
        output_dir=output_dir,
        panel_path=panel_path,
        baseline_legacy_contract=baseline_legacy_contract,
    )
    process = subprocess.Popen(command, cwd=str(Path(repo_root).resolve()), env=_fixed_worker_env(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    root_process = psutil.Process(process.pid)
    peak_rss = 0
    measurement_seen = False
    while process.poll() is None:
        state = marker_path.read_text(encoding="ascii").strip() if marker_path.is_file() else ""
        if state == "running":
            measurement_seen = True
            if measure_rss:
                peak_rss = max(peak_rss, _process_tree_rss(root_process))
        time.sleep(RSS_POLL_INTERVAL_SEC)
    stdout, stderr = process.communicate()
    if process.returncode != 0:
        raise BenchmarkError(
            f"worker failed case={case_id} repo={repo_root} returncode={process.returncode}\nSTDOUT:\n{stdout}\nSTDERR:\n{stderr}"
        )
    if not measurement_seen:
        raise BenchmarkError(f"worker never entered measurement interval: case={case_id}")
    result = _read_json(result_path)
    if measure_rss:
        result["peak_rss_bytes"] = peak_rss
    result["worker_stdout"] = stdout.splitlines()
    return result


def _worker_run(args: argparse.Namespace) -> dict[str, object]:
    repo_root = Path(args.repo_root).resolve()
    # The benchmark CLI itself is imported before the worker knows which
    # worktree it will execute. Remove application packages imported from the
    # harness worktree so an old baseline cannot accidentally reuse the
    # candidate's ``core`` or ``backtest`` package from ``sys.modules``.
    for name in tuple(sys.modules):
        if name == "__main__" or not name:
            continue
        if name == "tools" or name.startswith("tools."):
            continue
        if any(name == prefix or name.startswith(f"{prefix}.") for prefix in _APPLICATION_MODULE_PREFIXES):
            sys.modules.pop(name, None)
    sys.path[:] = [entry for entry in sys.path if str(entry or "").casefold() != str(ROOT).casefold()]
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
        time.sleep(1.0)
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

        cfg = apply_config_overrides(get_config(reload=True), _build_case_overrides(case, panel_path=panel_path, output_dir=output_dir / "artifacts"))
        universe_record = spec["inputs"]["universe"]  # type: ignore[index]
        universe_path = input_contracts._resolve_input_path(spec_path, universe_record["path"])
        stock_codes = tuple(line.strip() for line in universe_path.read_text(encoding="utf-8").splitlines() if line.strip())
        descriptor = load_strategy_descriptor(str(case["strategy_module"]), reload_module=True)
        marker.write_text("running", encoding="ascii")
        time.sleep(0.2)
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
    include_decision_artifacts = bool(isinstance(case_config, dict) and case_config.get("full_artifacts", False)) or str(case.get("id")) == "P0"
    stages = financial_stages_from_result(result, include_decision_artifacts=include_decision_artifacts)
    digest = write_financial_snapshot(stages, output_dir / "financial_snapshot")
    timings = {str(name): float(value) for name, value in sorted(getattr(result, "timings_sec", {}).items(), key=lambda item: str(item[0]).casefold())}
    decision_build = float(timings.get("decision_build", 0.0))
    engine_run = float(timings.get("engine_run", 0.0))
    measurement = {
        "panel_load_sec": float(timings.get("panel_load", timings.get("panel_read_price_panel", timings.get("batch_panel_preload_call", 0.0)))),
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
