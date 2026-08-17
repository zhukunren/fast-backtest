from __future__ import annotations

"""Record and audit the prospective six-task Codex/JSHS workflow campaign."""

import argparse
import json
import shutil
import statistics
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Mapping

from tools.paper_experiments.longitudinal_search import (
    ROOT,
    _json_read,
    _json_write,
    _run_and_measure,
    _sha256,
    _utc_now,
)


DEFAULT_PROTOCOL = (
    ROOT
    / "tools"
    / "paper_experiments"
    / "protocol_prospective_multitask_workflow_20260814.json"
)
DEFAULT_EVIDENCE_ROOT = (
    ROOT / "output" / "paper_experiments" / "prospective_multitask_workflow_20260814"
)
DEFAULT_AMENDMENT = (
    ROOT
    / "tools"
    / "paper_experiments"
    / "amendment_prospective_multitask_open_ended_20260814.json"
)


def _tasks(protocol: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    values = protocol.get("tasks")
    if not isinstance(values, list):
        raise ValueError("protocol tasks must be a list")
    result: dict[str, dict[str, Any]] = {}
    for value in values:
        if not isinstance(value, dict) or not isinstance(value.get("task_id"), str):
            raise ValueError("protocol task is malformed")
        task_id = str(value["task_id"])
        if task_id in result:
            raise ValueError(f"duplicate task id: {task_id}")
        result[task_id] = value
    expected_order = protocol.get("design", {}).get("task_order")
    if list(result) != expected_order:
        raise ValueError("task list does not match the frozen task order")
    return result


def _objectives(protocol: Mapping[str, Any]) -> list[dict[str, Any]]:
    values = protocol.get("measurement_contract", {}).get("development_objectives")
    if not isinstance(values, list) or not values:
        raise ValueError("development objectives are missing")
    return [dict(value) for value in values]


def classify_summary(
    summary: Mapping[str, Any], objectives: list[dict[str, Any]]
) -> tuple[str, list[dict[str, Any]]]:
    if not bool(summary.get("ok")) or str(summary.get("status")) != "completed":
        return "Invalid", []
    metrics = summary.get("metrics")
    if not isinstance(metrics, Mapping):
        return "Invalid", []
    checks: list[dict[str, Any]] = []
    for objective in objectives:
        name = str(objective["name"])
        operator = str(objective["operator"])
        threshold = float(objective["threshold"])
        if name not in metrics or metrics[name] is None:
            return "Invalid", checks
        actual = float(metrics[name])
        if operator == ">":
            passed = actual > threshold
        elif operator == "<":
            passed = actual < threshold
        elif operator == ">=":
            passed = actual >= threshold
        elif operator == "<=":
            passed = actual <= threshold
        else:
            raise ValueError(f"unsupported objective operator: {operator}")
        checks.append(
            {
                "name": name,
                "operator": operator,
                "threshold": threshold,
                "actual": actual,
                "passed": passed,
            }
        )
    return ("Passed" if all(item["passed"] for item in checks) else "Unmet"), checks


def _render_override(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=True, separators=(",", ":"))
    return str(value)


def _command(
    protocol: Mapping[str, Any],
    task: Mapping[str, Any],
    output_dir: Path,
    *,
    period: str,
) -> list[str]:
    measurement = protocol["measurement_contract"]
    period_spec = measurement[period]
    data = measurement["data"]
    command_spec = protocol["command"]
    command = [
        sys.executable,
        "tools/codex_strategy.py",
        "backtest",
        "--module",
        str(task["module"]),
        "--start-time",
        str(period_spec["start_time"]),
        "--end-time",
        str(period_spec["end_time"]),
        "--panel-source",
        str(command_spec["panel_source"]),
        "--panel-path",
        str(data["panel_path"]),
    ]
    if bool(command_spec.get("profile_timing")):
        command.append("--profile-timing")
    if period == "development":
        objective_by_name = {
            str(item["name"]): item for item in _objectives(protocol)
        }
        command.extend(
            [
                "--min-return",
                str(objective_by_name["cum_return"]["threshold"]),
                "--max-drawdown",
                str(objective_by_name["max_drawdown"]["threshold"]),
                "--min-win-rate",
                str(objective_by_name["actual_segment_win_rate"]["threshold"]),
            ]
        )
    command.extend(
        [
            "--min-slots",
            str(command_spec["minimum_slots"]),
            "--worker-timeout",
            str(command_spec["worker_timeout_sec"]),
            "--output-dir",
            str(output_dir),
        ]
    )
    overrides = measurement["fixed_overrides"]
    for key in sorted(overrides, key=str.casefold):
        command.extend(["--override", f"{key}={_render_override(overrides[key])}"])
    return command


def _frozen_protocol(evidence_root: Path) -> tuple[Path, dict[str, Any]]:
    frozen_path = evidence_root / "frozen_protocol.json"
    freeze_path = evidence_root / "freeze.json"
    if not frozen_path.is_file() or not freeze_path.is_file():
        raise FileNotFoundError("freeze the campaign protocol before running candidates")
    freeze = _json_read(freeze_path)
    if _sha256(frozen_path) != str(freeze.get("protocol_sha256")):
        raise ValueError("frozen protocol hash mismatch")
    return frozen_path, _json_read(frozen_path)


def _active_amendment(evidence_root: Path) -> dict[str, Any] | None:
    frozen_path = evidence_root / "frozen_amendment.json"
    freeze_path = evidence_root / "amendment_freeze.json"
    if not frozen_path.exists() and not freeze_path.exists():
        return None
    if not frozen_path.is_file() or not freeze_path.is_file():
        raise ValueError("amendment evidence is incomplete")
    freeze = _json_read(freeze_path)
    if _sha256(frozen_path) != str(freeze.get("amendment_sha256")):
        raise ValueError("frozen amendment hash mismatch")
    return _json_read(frozen_path)


def apply_amendment(amendment_path: Path, evidence_root: Path) -> dict[str, Any]:
    frozen_protocol, protocol = _frozen_protocol(evidence_root)
    amendment_path = amendment_path.resolve()
    amendment = _json_read(amendment_path)
    base = amendment.get("base_protocol")
    if not isinstance(base, dict):
        raise ValueError("amendment base protocol is missing")
    if base.get("experiment_id") != protocol.get("experiment_id"):
        raise ValueError("amendment experiment id mismatch")
    if str(base.get("sha256")) != _sha256(frozen_protocol):
        raise ValueError("amendment base protocol hash mismatch")
    frozen_amendment = evidence_root / "frozen_amendment.json"
    if frozen_amendment.exists() and _sha256(frozen_amendment) != _sha256(
        amendment_path
    ):
        raise ValueError("a different amendment is already active")
    shutil.copy2(amendment_path, frozen_amendment)
    reopened: list[str] = []
    for task_id in _tasks(protocol):
        task_root = evidence_root / "tasks" / task_id
        terminal_path = task_root / "terminal.json"
        if not terminal_path.is_file():
            continue
        terminal = _json_read(terminal_path)
        if terminal.get("terminal_reason") != "candidate_budget":
            continue
        historical = task_root / "terminal_pre_amendment.json"
        if historical.exists() and _sha256(historical) != _sha256(terminal_path):
            raise ValueError(f"pre-amendment terminal mismatch: {task_id}")
        shutil.copy2(terminal_path, historical)
        _json_write(
            task_root / "reopened.json",
            {
                "schema_version": 1,
                "task_id": task_id,
                "reason": "task-level candidate budget removed by frozen amendment",
                "amendment_sha256": _sha256(frozen_amendment),
                "pre_amendment_terminal_sha256": _sha256(historical),
                "next_candidate": len(_candidate_records(task_root)) + 1,
                "reopened_at_utc": _utc_now(),
            },
        )
        reopened.append(task_id)
    payload = {
        "schema_version": 1,
        "amendment_path": amendment_path.relative_to(ROOT).as_posix(),
        "amendment_sha256": _sha256(frozen_amendment),
        "frozen_copy": frozen_amendment.relative_to(ROOT).as_posix(),
        "base_protocol_sha256": _sha256(frozen_protocol),
        "reopened_tasks": reopened,
        "activated_at_utc": _utc_now(),
    }
    _json_write(evidence_root / "amendment_freeze.json", payload)
    write_report(evidence_root)
    return payload


def freeze_protocol(protocol_path: Path, evidence_root: Path) -> dict[str, Any]:
    protocol_path = protocol_path.resolve()
    evidence_root = evidence_root.resolve()
    protocol = _json_read(protocol_path)
    _tasks(protocol)
    _objectives(protocol)
    evidence_root.mkdir(parents=True, exist_ok=True)
    frozen_path = evidence_root / "frozen_protocol.json"
    if frozen_path.exists() and _sha256(frozen_path) != _sha256(protocol_path):
        raise ValueError("evidence root already contains a different frozen protocol")
    shutil.copy2(protocol_path, frozen_path)
    payload = {
        "schema_version": 1,
        "experiment_id": protocol["experiment_id"],
        "protocol_path": protocol_path.relative_to(ROOT).as_posix(),
        "protocol_sha256": _sha256(protocol_path),
        "frozen_copy": frozen_path.relative_to(ROOT).as_posix(),
        "frozen_at_utc": _utc_now(),
    }
    _json_write(evidence_root / "freeze.json", payload)
    write_report(evidence_root)
    return payload


def _candidate_records(task_root: Path) -> list[dict[str, Any]]:
    return [
        _json_read(path)
        for path in sorted(
            (task_root / "iterations").glob("candidate_*/record.json"),
            key=lambda item: item.as_posix().casefold(),
        )
    ]


def _write_task_trace(task_root: Path) -> None:
    records = _candidate_records(task_root)
    _json_write(
        task_root / "trace.json",
        {"schema_version": 1, "candidate_count": len(records), "records": records},
    )


def run_candidate(
    *,
    evidence_root: Path,
    task_id: str,
    candidate: int,
    decision: str,
) -> dict[str, Any]:
    frozen_path, protocol = _frozen_protocol(evidence_root)
    tasks = _tasks(protocol)
    if task_id not in tasks:
        raise ValueError(f"unknown task: {task_id}")
    task = tasks[task_id]
    task_root = evidence_root / "tasks" / task_id
    amendment = _active_amendment(evidence_root)
    terminal_path = task_root / "terminal.json"
    if terminal_path.is_file():
        terminal = _json_read(terminal_path)
        if terminal.get("terminal_reason") == "first_passage" or amendment is None:
            raise ValueError(f"task is already terminal: {task_id}")
    existing = _candidate_records(task_root)
    if candidate != len(existing) + 1:
        raise ValueError(
            f"candidate must be contiguous for {task_id}: expected {len(existing) + 1}"
        )
    maximum = (
        None
        if amendment is not None
        else int(protocol["design"]["maximum_candidates_per_task"])
    )
    if maximum is not None and candidate > maximum:
        raise ValueError(f"candidate exceeds frozen maximum: {candidate} > {maximum}")
    strategy_path = ROOT / str(task["strategy_path"])
    if not strategy_path.is_file():
        raise FileNotFoundError(strategy_path)
    iteration_dir = task_root / "iterations" / f"candidate_{candidate:04d}"
    iteration_dir.mkdir(parents=True, exist_ok=False)
    source_path = iteration_dir / "strategy.py"
    shutil.copy2(strategy_path, source_path)
    shutil.copy2(frozen_path, iteration_dir / "protocol.json")
    run_output = iteration_dir / "run_output"
    command = _command(protocol, task, run_output, period="development")
    before = {
        "schema_version": 1,
        "experiment_id": protocol["experiment_id"],
        "task_id": task_id,
        "candidate": candidate,
        "decision": decision,
        "source_path": str(task["strategy_path"]),
        "source_sha256": _sha256(source_path),
        "protocol_sha256": _sha256(frozen_path),
        "prepared_at_utc": _utc_now(),
        "command": command,
        "command_display": subprocess.list2cmdline(command),
    }
    _json_write(iteration_dir / "before.json", before)
    measurement = _run_and_measure(
        command, iteration_dir / "stdout.txt", iteration_dir / "stderr.txt"
    )
    summary_path = run_output / "summary.json"
    summary = _json_read(summary_path) if summary_path.is_file() else {}
    classification, checks = classify_summary(summary, _objectives(protocol))
    record = {
        **before,
        **measurement,
        "classification": classification,
        "objective_checks": checks,
        "summary_present": summary_path.is_file(),
        "summary_sha256": _sha256(summary_path) if summary_path.is_file() else None,
        "summary": summary,
    }
    _json_write(iteration_dir / "record.json", record)
    _write_task_trace(task_root)
    if classification == "Passed" or (
        maximum is not None and candidate == maximum
    ):
        terminal_source = task_root / "terminal_strategy.py"
        shutil.copy2(source_path, terminal_source)
        terminal = {
            "schema_version": 1,
            "task_id": task_id,
            "terminal_reason": (
                "first_passage" if classification == "Passed" else "candidate_budget"
            ),
            "terminal_candidate": candidate,
            "classification": classification,
            "source_sha256": _sha256(terminal_source),
            "record_path": (iteration_dir / "record.json").relative_to(ROOT).as_posix(),
            "record_sha256": _sha256(iteration_dir / "record.json"),
            "terminal_at_utc": _utc_now(),
        }
        _json_write(task_root / "terminal.json", terminal)
    write_report(evidence_root)
    return record


def _task_summary(
    evidence_root: Path,
    task: Mapping[str, Any],
    amendment: Mapping[str, Any] | None,
) -> dict[str, Any]:
    task_id = str(task["task_id"])
    task_root = evidence_root / "tasks" / task_id
    records = _candidate_records(task_root)
    states = [str(item["classification"]) for item in records]
    terminal_path = task_root / "terminal.json"
    terminal = _json_read(terminal_path) if terminal_path.is_file() else None
    effective_terminal = terminal
    if (
        amendment is not None
        and terminal is not None
        and terminal.get("terminal_reason") == "candidate_budget"
    ):
        effective_terminal = None
    latest_metrics = records[-1].get("summary", {}).get("metrics", {}) if records else {}
    first_passage = states.index("Passed") + 1 if "Passed" in states else None
    return {
        "task_id": task_id,
        "rule_family": task["rule_family"],
        "module": task["module"],
        "candidate_count": len(records),
        "state_counts": {
            state: int(Counter(states).get(state, 0))
            for state in ("Invalid", "Unmet", "Passed")
        },
        "first_passage_candidate": first_passage,
        "terminal": effective_terminal,
        "pre_amendment_terminal": (
            terminal if effective_terminal is None else None
        ),
        "latest_development_metrics": latest_metrics,
    }


def effective_design(
    protocol: Mapping[str, Any], amendment: Mapping[str, Any] | None
) -> dict[str, Any]:
    design = dict(protocol["design"])
    if amendment is None:
        return design
    changes = amendment.get("changes")
    if not isinstance(changes, Mapping):
        raise ValueError("active amendment has no changes mapping")
    for name in (
        "maximum_candidates_per_task",
        "maximum_search_wall_time_sec",
        "stopping_rule",
    ):
        if name in changes:
            design[name] = changes[name]
    design["worker_timeout_role"] = changes.get("worker_timeout_role")
    design["open_ended_amendment_id"] = amendment.get("amendment_id")
    return design


def write_report(evidence_root: Path) -> dict[str, Any]:
    frozen_path, protocol = _frozen_protocol(evidence_root)
    amendment = _active_amendment(evidence_root)
    task_rows = [
        _task_summary(evidence_root, task, amendment)
        for task in _tasks(protocol).values()
    ]
    completed = [row for row in task_rows if row["terminal"] is not None]
    passed = [row for row in task_rows if row["first_passage_candidate"] is not None]
    all_records = [
        record
        for task in _tasks(protocol).values()
        for record in _candidate_records(evidence_root / "tasks" / str(task["task_id"]))
    ]
    valid_candidates = sum(
        str(record["classification"]) in {"Unmet", "Passed"}
        for record in all_records
    )
    sealed_rows = []
    for task in _tasks(protocol).values():
        sealed_path = evidence_root / "tasks" / str(task["task_id"]) / "sealed" / "record.json"
        if sealed_path.is_file():
            sealed_rows.append(_json_read(sealed_path))
    first_passages = [int(row["first_passage_candidate"]) for row in passed]
    report = {
        "schema_version": 1,
        "experiment_id": protocol["experiment_id"],
        "valid": True,
        "protocol_sha256": _sha256(frozen_path),
        "claim_boundary": protocol["claim_boundary"],
        "base_design": protocol["design"],
        "design": effective_design(protocol, amendment),
        "protocol_amendment": amendment,
        "task_results": task_rows,
        "aggregate": {
            "task_count": len(task_rows),
            "terminal_task_count": len(completed),
            "development_pass_count": len(passed),
            "development_pass_rate": len(passed) / len(task_rows),
            "candidate_count": len(all_records),
            "valid_candidate_count": valid_candidates,
            "valid_candidate_rate": (
                valid_candidates / len(all_records) if all_records else None
            ),
            "median_first_passage_candidate": (
                statistics.median(first_passages) if first_passages else None
            ),
            "sealed_task_count": len(sealed_rows),
        },
        "sealed_results": sealed_rows,
        "updated_at_utc": _utc_now(),
    }
    _json_write(evidence_root / "report.json", report)
    return report


def run_sealed(evidence_root: Path) -> dict[str, Any]:
    frozen_path, protocol = _frozen_protocol(evidence_root)
    tasks = _tasks(protocol)
    for task_id in tasks:
        terminal_path = evidence_root / "tasks" / task_id / "terminal.json"
        if not terminal_path.is_file():
            raise ValueError("all development tasks must be terminal before sealed validation")
        if _json_read(terminal_path).get("terminal_reason") != "first_passage":
            raise ValueError("sealed validation requires a first-passage terminal for every task")
    for task_id, task in tasks.items():
        task_root = evidence_root / "tasks" / task_id
        sealed_dir = task_root / "sealed"
        if sealed_dir.exists():
            raise FileExistsError(f"sealed result already exists: {task_id}")
        terminal = _json_read(task_root / "terminal.json")
        strategy_path = ROOT / str(task["strategy_path"])
        if _sha256(strategy_path) != str(terminal["source_sha256"]):
            raise ValueError(f"source changed after terminal state: {task_id}")
        sealed_dir.mkdir(parents=True)
        source_copy = sealed_dir / "strategy.py"
        shutil.copy2(strategy_path, source_copy)
        shutil.copy2(frozen_path, sealed_dir / "protocol.json")
        run_output = sealed_dir / "run_output"
        command = _command(protocol, task, run_output, period="sealed")
        before = {
            "schema_version": 1,
            "experiment_id": protocol["experiment_id"],
            "task_id": task_id,
            "source_sha256": _sha256(source_copy),
            "protocol_sha256": _sha256(frozen_path),
            "prepared_at_utc": _utc_now(),
            "command": command,
            "command_display": subprocess.list2cmdline(command),
        }
        _json_write(sealed_dir / "before.json", before)
        measurement = _run_and_measure(
            command, sealed_dir / "stdout.txt", sealed_dir / "stderr.txt"
        )
        summary_path = run_output / "summary.json"
        summary = _json_read(summary_path) if summary_path.is_file() else {}
        classification, checks = classify_summary(summary, _objectives(protocol))
        record = {
            **before,
            **measurement,
            "classification_against_development_thresholds": classification,
            "threshold_checks_descriptive_only": checks,
            "summary_present": summary_path.is_file(),
            "summary_sha256": _sha256(summary_path) if summary_path.is_file() else None,
            "summary": summary,
            "feedback_to_authoring": False,
        }
        _json_write(sealed_dir / "record.json", record)
    return write_report(evidence_root)


def audit_evidence(evidence_root: Path) -> dict[str, Any]:
    frozen_path, protocol = _frozen_protocol(evidence_root)
    failures: list[str] = []
    for task_id, task in _tasks(protocol).items():
        task_root = evidence_root / "tasks" / task_id
        records = _candidate_records(task_root)
        for expected, record in enumerate(records, start=1):
            if int(record.get("candidate", 0)) != expected:
                failures.append(f"noncontiguous candidate: {task_id}/{expected}")
                continue
            iteration = task_root / "iterations" / f"candidate_{expected:04d}"
            source_path = iteration / "strategy.py"
            summary_path = iteration / "run_output" / "summary.json"
            if not source_path.is_file() or _sha256(source_path) != record.get("source_sha256"):
                failures.append(f"source hash mismatch: {task_id}/{expected}")
            if not summary_path.is_file() or _sha256(summary_path) != record.get("summary_sha256"):
                failures.append(f"summary hash mismatch: {task_id}/{expected}")
            state, checks = classify_summary(record.get("summary", {}), _objectives(protocol))
            if state != record.get("classification") or checks != record.get("objective_checks"):
                failures.append(f"classification mismatch: {task_id}/{expected}")
        terminal_path = task_root / "terminal.json"
        if terminal_path.is_file():
            terminal = _json_read(terminal_path)
            terminal_source = task_root / "terminal_strategy.py"
            if not terminal_source.is_file() or _sha256(terminal_source) != terminal.get("source_sha256"):
                failures.append(f"terminal source mismatch: {task_id}")
        sealed_path = task_root / "sealed" / "record.json"
        if sealed_path.is_file():
            sealed = _json_read(sealed_path)
            sealed_source = task_root / "sealed" / "strategy.py"
            if not sealed_source.is_file() or _sha256(sealed_source) != sealed.get("source_sha256"):
                failures.append(f"sealed source mismatch: {task_id}")
    report = write_report(evidence_root)
    result = {
        "schema_version": 1,
        "valid": not failures,
        "protocol_sha256": _sha256(frozen_path),
        "report_sha256": _sha256(evidence_root / "report.json"),
        "failures": failures,
        "aggregate": report["aggregate"],
        "audited_at_utc": _utc_now(),
    }
    _json_write(evidence_root / "audit.json", result)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protocol", type=Path, default=DEFAULT_PROTOCOL)
    parser.add_argument("--evidence-root", type=Path, default=DEFAULT_EVIDENCE_ROOT)
    subparsers = parser.add_subparsers(dest="action", required=True)
    subparsers.add_parser("freeze")
    amend_parser = subparsers.add_parser("amend")
    amend_parser.add_argument("--amendment", type=Path, default=DEFAULT_AMENDMENT)
    run_parser = subparsers.add_parser("run")
    run_parser.add_argument("--task", required=True)
    run_parser.add_argument("--candidate", type=int, required=True)
    run_parser.add_argument("--decision", required=True)
    subparsers.add_parser("seal")
    subparsers.add_parser("report")
    subparsers.add_parser("audit")
    args = parser.parse_args(argv)
    evidence_root = args.evidence_root.resolve()
    if args.action == "freeze":
        result = freeze_protocol(args.protocol.resolve(), evidence_root)
    elif args.action == "amend":
        result = apply_amendment(args.amendment.resolve(), evidence_root)
    elif args.action == "run":
        result = run_candidate(
            evidence_root=evidence_root,
            task_id=str(args.task),
            candidate=int(args.candidate),
            decision=str(args.decision),
        )
    elif args.action == "seal":
        result = run_sealed(evidence_root)
    elif args.action == "report":
        result = write_report(evidence_root)
    else:
        result = audit_evidence(evidence_root)
    display = result
    if args.action == "run":
        display = {
            "task_id": result["task_id"],
            "candidate": result["candidate"],
            "classification": result["classification"],
            "metrics": result.get("summary", {}).get("metrics", {}),
            "return_code": result["return_code"],
            "wall_sec": result["wall_sec"],
        }
    elif args.action in {"seal", "report"}:
        display = {
            "valid": result["valid"],
            "aggregate": result["aggregate"],
            "sealed_results": [
                {
                    "task_id": item["task_id"],
                    "classification_against_development_thresholds": item[
                        "classification_against_development_thresholds"
                    ],
                    "metrics": item.get("summary", {}).get("metrics", {}),
                }
                for item in result.get("sealed_results", [])
            ],
        }
    print(json.dumps(display, ensure_ascii=False, sort_keys=True))
    return 0 if bool(result.get("valid", True)) else 1


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "audit_evidence",
    "apply_amendment",
    "classify_summary",
    "effective_design",
    "freeze_protocol",
    "run_candidate",
    "run_sealed",
    "write_report",
]
