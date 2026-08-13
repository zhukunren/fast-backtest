from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psutil


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PROTOCOL = (
    ROOT / "tools" / "paper_experiments" / "protocol_longitudinal_search_20260812.json"
)
DEFAULT_EVIDENCE_ROOT = (
    ROOT / "output" / "paper_experiments" / "codex_longitudinal_search_20260812"
)


def _json_read(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"expected a JSON object: {path}")
    return payload


def _json_write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _command(protocol: dict[str, Any], output_dir: Path) -> list[str]:
    command_spec = protocol["command"]
    arguments = [str(item) for item in command_spec["arguments_before_overrides"]]
    arguments.extend([str(command_spec["output_option"]), str(output_dir)])
    for key in sorted(protocol["fixed_overrides"], key=str.casefold):
        value = protocol["fixed_overrides"][key]
        if isinstance(value, bool):
            rendered = "true" if value else "false"
        elif isinstance(value, (dict, list)):
            rendered = json.dumps(value, ensure_ascii=True, separators=(",", ":"))
        else:
            rendered = str(value)
        arguments.extend([str(command_spec["override_option"]), f"{key}={rendered}"])
    return [sys.executable, *arguments]


def _strict_classification(summary: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    if not bool(summary.get("ok")) or str(summary.get("status")) != "completed":
        return "Invalid", []
    metrics = summary.get("metrics")
    if not isinstance(metrics, dict):
        return "Invalid", []
    definitions = (
        ("cum_return", ">", 5.0),
        ("max_drawdown", "<", 0.30),
        ("actual_segment_win_rate", ">", 0.55),
    )
    checks: list[dict[str, Any]] = []
    for name, operator, threshold in definitions:
        actual = metrics.get(name)
        if actual is None:
            return "Invalid", checks
        numeric = float(actual)
        passed = numeric > threshold if operator == ">" else numeric < threshold
        checks.append(
            {
                "name": name,
                "actual": numeric,
                "operator": operator,
                "threshold": threshold,
                "passed": passed,
            }
        )
    return ("Passed" if all(item["passed"] for item in checks) else "Unmet"), checks


def _process_tree_rss(process: psutil.Process) -> int:
    total = 0
    candidates = [process]
    try:
        candidates.extend(process.children(recursive=True))
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        pass
    for candidate in candidates:
        try:
            total += int(candidate.memory_info().rss)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return total


def _run_and_measure(command: list[str], stdout_path: Path, stderr_path: Path) -> dict[str, Any]:
    started_wall = time.perf_counter()
    started_utc = _utc_now()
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
        peak_rss = max(peak_rss, _process_tree_rss(measured))
        return_code = int(process.wait())
    return {
        "started_at_utc": started_utc,
        "completed_at_utc": _utc_now(),
        "wall_sec": time.perf_counter() - started_wall,
        "process_tree_peak_rss_bytes": peak_rss,
        "return_code": return_code,
    }


def _trace_records(evidence_root: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    iteration_root = evidence_root / "iterations"
    if not iteration_root.exists():
        return records
    for path in sorted(iteration_root.glob("iteration_*/record.json"), key=lambda item: item.as_posix().casefold()):
        records.append(_json_read(path))
    return records


def _write_trace(evidence_root: Path) -> None:
    records = _trace_records(evidence_root)
    _json_write(
        evidence_root / "trace.json",
        {
            "schema_version": 1,
            "iteration_count": len(records),
            "records": records,
        },
    )


def run_iteration(
    *,
    protocol_path: Path,
    evidence_root: Path,
    iteration: int,
    decision: str,
) -> dict[str, Any]:
    protocol = _json_read(protocol_path)
    strategy_path = ROOT / str(protocol["search"]["strategy_path"])
    if not strategy_path.is_file():
        raise FileNotFoundError(strategy_path)
    iteration_dir = evidence_root / "iterations" / f"iteration_{iteration:04d}"
    if iteration_dir.exists():
        raise FileExistsError(f"iteration evidence already exists: {iteration_dir}")
    run_output = iteration_dir / "run_output"
    iteration_dir.mkdir(parents=True)
    source_snapshot = iteration_dir / "strategy.py"
    shutil.copy2(strategy_path, source_snapshot)
    shutil.copy2(protocol_path, iteration_dir / "protocol.json")
    command = _command(protocol, run_output)
    before = {
        "schema_version": 1,
        "iteration": iteration,
        "decision": decision,
        "source_path": str(strategy_path.relative_to(ROOT)).replace("\\", "/"),
        "source_sha256": _sha256(source_snapshot),
        "protocol_sha256": _sha256(protocol_path),
        "command": command,
        "command_display": subprocess.list2cmdline(command),
        "prepared_at_utc": _utc_now(),
    }
    _json_write(iteration_dir / "before.json", before)
    measurement = _run_and_measure(
        command,
        iteration_dir / "stdout.txt",
        iteration_dir / "stderr.txt",
    )
    summary_path = run_output / "summary.json"
    summary = _json_read(summary_path) if summary_path.is_file() else {}
    classification, strict_checks = _strict_classification(summary)
    record = {
        **before,
        **measurement,
        "classification": classification,
        "strict_checks": strict_checks,
        "summary_present": summary_path.is_file(),
        "summary_sha256": _sha256(summary_path) if summary_path.is_file() else None,
        "summary": summary,
    }
    _json_write(iteration_dir / "record.json", record)
    _write_trace(evidence_root)
    return record


def freeze_protocol(protocol_path: Path, evidence_root: Path) -> dict[str, Any]:
    if not protocol_path.is_file():
        raise FileNotFoundError(protocol_path)
    evidence_root.mkdir(parents=True, exist_ok=True)
    frozen_path = evidence_root / "frozen_protocol.json"
    if frozen_path.exists() and _sha256(frozen_path) != _sha256(protocol_path):
        raise ValueError("the evidence root already contains a different frozen protocol")
    shutil.copy2(protocol_path, frozen_path)
    payload = {
        "protocol_path": str(protocol_path.relative_to(ROOT)).replace("\\", "/"),
        "protocol_sha256": _sha256(protocol_path),
        "frozen_copy": str(frozen_path.relative_to(ROOT)).replace("\\", "/"),
    }
    _json_write(evidence_root / "freeze.json", payload)
    return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--protocol", type=Path, default=DEFAULT_PROTOCOL)
    parser.add_argument("--evidence-root", type=Path, default=DEFAULT_EVIDENCE_ROOT)
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("freeze")
    run_parser = subparsers.add_parser("run")
    run_parser.add_argument("--iteration", type=int, required=True)
    run_parser.add_argument("--decision", required=True)
    args = parser.parse_args()
    protocol_path = args.protocol.resolve()
    evidence_root = args.evidence_root.resolve()
    if args.command == "freeze":
        result = freeze_protocol(protocol_path, evidence_root)
    else:
        result = run_iteration(
            protocol_path=protocol_path,
            evidence_root=evidence_root,
            iteration=int(args.iteration),
            decision=str(args.decision),
        )
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
