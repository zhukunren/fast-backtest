from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import psutil

from .common import canonical_json_bytes, environment_identity, sha256_bytes
from .longitudinal_search import ROOT, _command, _json_read, _json_write


DEFAULT_VALIDATION_PROTOCOL = (
    ROOT
    / "tools"
    / "paper_experiments"
    / "protocol_codex_system_validation_v2_20260812.json"
)
DEFAULT_OUTPUT_DIR = (
    ROOT
    / "output"
    / "paper_experiments"
    / "codex_system_validation_20260812"
    / "final_strategy_replay_v2"
)
REPLAY_SCHEMA_VERSION = 1


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _process_tree_rss(process: psutil.Process) -> int:
    candidates = [process]
    try:
        candidates.extend(process.children(recursive=True))
    except (psutil.AccessDenied, psutil.NoSuchProcess):
        pass
    total = 0
    for candidate in candidates:
        try:
            total += int(candidate.memory_info().rss)
        except (psutil.AccessDenied, psutil.NoSuchProcess):
            continue
    return total


def normalized_summary(summary: dict[str, Any]) -> dict[str, Any]:
    metrics = summary.get("metrics")
    compiled = summary.get("compiled_plan")
    universe = summary.get("universe")
    stages = summary.get("stages")
    static_check = summary.get("static_check")
    contract_check = summary.get("contract_check")
    identity = summary.get("identity")
    if not all(
        isinstance(item, dict)
        for item in (
            metrics,
            compiled,
            universe,
            stages,
            static_check,
            contract_check,
            identity,
        )
    ):
        raise ValueError("summary is missing a normalized replay section")
    stable_metrics = {
        key: metrics[key]
        for key in sorted(metrics, key=str.casefold)
        if key not in {"duration_sec", "stage_timings_sec"}
    }
    stage_names = (
        "compile",
        "framework",
        "precheck",
        "security",
        "static_diagnostics",
    )
    return {
        "ok": bool(summary.get("ok")),
        "status": str(summary.get("status")),
        "objective_passed": bool((summary.get("objective") or {}).get("passed")),
        "metrics": stable_metrics,
        "identity": {
            "strategy_module": identity.get("strategy_module"),
            "strategy_source_sha256": identity.get("strategy_source_sha256"),
        },
        "compiled_plan": {
            "strategy_spec_hash": compiled.get("strategy_spec_hash"),
        },
        "universe": {
            "stock_count": (universe.get("metadata") or {}).get("resolved_count"),
            "stock_code_hash": universe.get("stock_code_hash"),
        },
        "contract": {
            "ok": bool(contract_check.get("ok")),
            "status": contract_check.get("status"),
        },
        "static_check_ok": bool(static_check.get("ok")),
        "stages": {
            name: (stages.get(name) or {}).get("status") for name in stage_names
        },
    }


def _run_once(
    *,
    search_protocol: dict[str, Any],
    repeat_dir: Path,
) -> dict[str, Any]:
    repeat_dir.mkdir(parents=True, exist_ok=False)
    output_dir = repeat_dir / "run_output"
    command = _command(search_protocol, output_dir)
    stdout_path = repeat_dir / "stdout.txt"
    stderr_path = repeat_dir / "stderr.txt"
    started = time.perf_counter()
    peak_rss = 0
    with stdout_path.open("w", encoding="utf-8", newline="") as stdout_handle, stderr_path.open(
        "w", encoding="utf-8", newline=""
    ) as stderr_handle:
        process = subprocess.Popen(
            command,
            cwd=ROOT,
            stdout=stdout_handle,
            stderr=stderr_handle,
            text=True,
            creationflags=int(getattr(subprocess, "CREATE_NO_WINDOW", 0)),
        )
        measured = psutil.Process(process.pid)
        while process.poll() is None:
            peak_rss = max(peak_rss, _process_tree_rss(measured))
            time.sleep(0.05)
        return_code = int(process.wait())
    summary_path = output_dir / "summary.json"
    if return_code != 0 or not summary_path.is_file():
        raise RuntimeError(
            f"replay failed return_code={return_code}; see {stderr_path}"
        )
    summary = _json_read(summary_path)
    normalized = normalized_summary(summary)
    normalized_digest = sha256_bytes(canonical_json_bytes(normalized))
    _json_write(repeat_dir / "normalized_summary.json", normalized)
    result = {
        "repeat": int(repeat_dir.name.split("_")[-1]),
        "return_code": return_code,
        "wall_sec": time.perf_counter() - started,
        "process_tree_peak_rss_bytes": peak_rss,
        "summary_sha256": _sha256_file(summary_path),
        "normalized_digest": normalized_digest,
        "normalized_summary": normalized,
        "command": command,
    }
    _json_write(repeat_dir / "result.json", result)
    return result


def run_final_strategy_replay(
    *,
    validation_protocol_path: Path,
    output_dir: Path,
) -> dict[str, Any]:
    validation_protocol_path = validation_protocol_path.resolve()
    validation = _json_read(validation_protocol_path)
    strategy = validation["final_strategy"]
    strategy_path = ROOT / str(strategy["path"])
    actual_source_sha256 = _sha256_file(strategy_path)
    expected_source_sha256 = str(strategy["source_sha256"])
    if actual_source_sha256 != expected_source_sha256:
        raise ValueError(
            "final strategy source hash differs from the validation protocol: "
            f"{actual_source_sha256} != {expected_source_sha256}"
        )
    search_evidence = validation["search_evidence"]
    search_protocol_path = ROOT / str(search_evidence["pre_search_protocol"])
    actual_search_protocol_sha256 = _sha256_file(search_protocol_path)
    expected_search_protocol_sha256 = str(
        search_evidence["pre_search_protocol_sha256"]
    )
    if actual_search_protocol_sha256 != expected_search_protocol_sha256:
        raise ValueError("pre-search protocol hash differs from validation protocol")
    baseline_record_path = ROOT / str(search_evidence["first_passage_record"])
    baseline_record = _json_read(baseline_record_path)
    baseline_summary = baseline_record.get("summary")
    if not isinstance(baseline_summary, dict):
        raise ValueError("first-passage record has no summary")
    baseline_normalized = normalized_summary(baseline_summary)
    baseline_digest = sha256_bytes(canonical_json_bytes(baseline_normalized))
    search_protocol = _json_read(search_protocol_path)
    repeat_count = int(validation["replay"]["repeat_count"])
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=False)
    _json_write(output_dir / "baseline_normalized_summary.json", baseline_normalized)
    repeats: list[dict[str, Any]] = []
    failures: list[dict[str, str]] = []
    for repeat in range(1, repeat_count + 1):
        try:
            repeats.append(
                _run_once(
                    search_protocol=search_protocol,
                    repeat_dir=output_dir / f"repeat_{repeat:02d}",
                )
            )
        except Exception as exc:
            failures.append(
                {
                    "repeat": str(repeat),
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                }
            )
            break
    digests = {str(item["normalized_digest"]) for item in repeats}
    valid = (
        not failures
        and len(repeats) == repeat_count
        and digests == {baseline_digest}
    )
    report = {
        "schema_version": REPLAY_SCHEMA_VERSION,
        "experiment_id": validation["experiment_id"],
        "valid": valid,
        "validation_protocol": str(validation_protocol_path),
        "validation_protocol_sha256": _sha256_file(validation_protocol_path),
        "search_protocol_sha256": actual_search_protocol_sha256,
        "strategy_source_sha256": actual_source_sha256,
        "baseline_normalized_digest": baseline_digest,
        "repeat_count": repeat_count,
        "exact_digest_count": len(digests),
        "all_match_first_passage": bool(digests == {baseline_digest}),
        "repeats": repeats,
        "failures": failures,
        "environment": environment_identity(),
    }
    _json_write(output_dir / "report.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--protocol",
        type=Path,
        default=DEFAULT_VALIDATION_PROTOCOL,
    )
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()
    report = run_final_strategy_replay(
        validation_protocol_path=args.protocol,
        output_dir=args.output_dir,
    )
    print(
        json.dumps(
            {
                "valid": report["valid"],
                "repeat_count": report["repeat_count"],
                "normalized_digest": report["baseline_normalized_digest"],
                "report": str(args.output_dir.resolve() / "report.json"),
            },
            ensure_ascii=True,
            sort_keys=True,
        )
    )
    return 0 if bool(report["valid"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
