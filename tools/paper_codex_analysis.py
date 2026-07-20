"""Fail-closed analysis of the frozen Codex conformance experiment."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_codex_conformance import (  # noqa: E402
    DEFAULT_OUTPUT_ROOT,
    DEFAULT_TASKS,
    build_prompt,
    evaluate_code,
)
from tools.paper_codex_statistics import (  # noqa: E402
    binary_metrics,
    cluster_draws,
    holm_adjust,
    issue_metrics,
    latency_metrics,
)

DEFAULT_PROTOCOL = ROOT / "paper" / "control_plane" / "experiment_protocol.json"
DEFAULT_JSON_OUT = DEFAULT_OUTPUT_ROOT / "analysis.json"
ENDPOINTS = ("full_conformance", "syntax_ok", "static_contract_ok", "security_ok")
PRIMARY_ENDPOINT = "full_conformance"
BOOTSTRAP_SEED = 20260718
BOOTSTRAP_REPLICATES = 20_000
MISSING_CODES = {"missing_result", "missing_evidence_file"}
TECHNICAL_CODES = {
    "empty_event_stream",
    "invalid_elapsed_sec",
    "invalid_event_json",
    "invalid_last_message",
    "invalid_result",
    "invalid_result_json",
    "missing_candidate_code",
    "missing_evaluation",
    "nonzero_returncode",
    "response_parse_error",
    "timed_out",
}


@dataclass(frozen=True, order=True)
class Cell:
    task_id: str
    condition: str
    replicate: int
    category: str

    @property
    def cell_id(self) -> str:
        return f"{self.task_id}|{self.condition}|r{self.replicate:02d}"


class ExperimentIntegrityError(ValueError):
    """Raised when the complete frozen experiment is not available for analysis."""

    def __init__(self, issues: list[dict[str, str]]) -> None:
        super().__init__(f"experiment integrity failed with {len(issues)} issue(s)")
        self.issues = issues


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_experiment_plan(
    *, protocol_path: Path = DEFAULT_PROTOCOL, tasks_path: Path = DEFAULT_TASKS
) -> dict[str, Any]:
    protocol = _read_json(Path(protocol_path))
    task_payload = _read_json(Path(tasks_path))
    llm = protocol.get("llm_conformance") if isinstance(protocol, dict) else None
    tasks = task_payload.get("tasks") if isinstance(task_payload, dict) else None
    if not isinstance(llm, dict) or not isinstance(tasks, list):
        raise ValueError("invalid experiment protocol or task corpus")
    conditions = llm.get("conditions")
    replicates = llm.get("replicates_per_task_condition")
    if not isinstance(conditions, list) or not conditions or not all(isinstance(x, str) and x for x in conditions):
        raise ValueError("llm_conformance.conditions must be a non-empty string list")
    if len(set(conditions)) != len(conditions):
        raise ValueError("llm_conformance.conditions contains duplicates")
    if isinstance(replicates, bool) or not isinstance(replicates, int) or replicates < 1:
        raise ValueError("replicates_per_task_condition must be a positive integer")
    normalized_tasks: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in tasks:
        if not isinstance(item, dict):
            raise ValueError("each task must be an object")
        task_id = str(item.get("id") or "")
        request = str(item.get("request") or "")
        if not task_id or not request or task_id in seen:
            raise ValueError("task ids and requests must be non-empty and task ids unique")
        seen.add(task_id)
        normalized_tasks.append(
            {"id": task_id, "request": request, "category": str(item.get("category") or "")}
        )
    normalized_tasks.sort(key=lambda item: item["id"].casefold())
    planned = len(normalized_tasks) * len(conditions) * replicates
    if int(llm.get("task_count", -1)) != len(normalized_tasks):
        raise ValueError("protocol task_count does not match task corpus")
    if int(llm.get("planned_runs", -1)) != planned:
        raise ValueError("protocol planned_runs does not match the factorial design")
    cells = [
        Cell(task["id"], condition, replicate, task["category"])
        for task in normalized_tasks
        for condition in conditions
        for replicate in range(1, replicates + 1)
    ]
    return {
        "protocol": protocol,
        "tasks": normalized_tasks,
        "conditions": tuple(conditions),
        "replicates": replicates,
        "cells": cells,
        "protocol_sha256": _sha256(Path(protocol_path)),
        "tasks_sha256": _sha256(Path(tasks_path)),
    }


def _issue(issues: list[dict[str, str]], code: str, cell_id: str, detail: str) -> None:
    issues.append({"code": code, "cell_id": cell_id, "detail": detail})


def _validate_evidence_files(
    *, run_dir: Path, cell: Cell, task: dict[str, str], result: dict[str, Any], issues: list[dict[str, str]]
) -> str:
    for name in ("events.jsonl", "last_message.json", "prompt.txt", "stderr.txt"):
        if not (run_dir / name).is_file():
            _issue(issues, "missing_evidence_file", cell.cell_id, name)
    prompt_path = run_dir / "prompt.txt"
    if prompt_path.is_file():
        expected = build_prompt(task, condition=cell.condition)
        if prompt_path.read_text(encoding="utf-8") != expected:
            _issue(issues, "prompt_mismatch", cell.cell_id, "prompt.txt does not match the frozen task/condition")
    events_path = run_dir / "events.jsonl"
    thread_id = ""
    if events_path.is_file():
        raw_events = events_path.read_text(encoding="utf-8")
        if not raw_events.strip():
            _issue(issues, "empty_event_stream", cell.cell_id, "events.jsonl is empty")
        events: list[dict[str, Any]] = []
        for line_number, line in enumerate(raw_events.splitlines(), start=1):
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError as exc:
                _issue(issues, "invalid_event_json", cell.cell_id, f"line {line_number}: {exc}")
                continue
            if not isinstance(event, dict):
                _issue(issues, "invalid_event_json", cell.cell_id, f"line {line_number}: not an object")
                continue
            events.append(event)
        starts = [event for event in events if event.get("type") == "thread.started"]
        completions = [event for event in events if event.get("type") == "turn.completed"]
        agent_messages = [
            event.get("item", {}).get("text")
            for event in events
            if event.get("type") == "item.completed"
            and isinstance(event.get("item"), dict)
            and event["item"].get("type") == "agent_message"
        ]
        if len(starts) != 1:
            _issue(issues, "thread_started_cardinality", cell.cell_id, f"observed {len(starts)}, expected 1")
        elif not isinstance(starts[0].get("thread_id"), str) or not str(starts[0].get("thread_id")).strip():
            _issue(issues, "missing_thread_id", cell.cell_id, "thread.started has no thread_id")
        else:
            thread_id = str(starts[0]["thread_id"])
        if len(completions) != 1:
            _issue(issues, "turn_completed_cardinality", cell.cell_id, f"observed {len(completions)}, expected 1")
        if not agent_messages:
            _issue(issues, "missing_event_response", cell.cell_id, "no completed agent_message event")
        else:
            try:
                event_response = json.loads(str(agent_messages[-1]))
            except json.JSONDecodeError as exc:
                _issue(issues, "invalid_event_response", cell.cell_id, str(exc))
            else:
                if event_response != result.get("response"):
                    _issue(issues, "event_response_mismatch", cell.cell_id, "final agent_message differs from result.response")
    message_path = run_dir / "last_message.json"
    if message_path.is_file():
        try:
            message = _read_json(message_path)
        except (OSError, json.JSONDecodeError) as exc:
            _issue(issues, "invalid_last_message", cell.cell_id, str(exc))
        else:
            if message != result.get("response"):
                _issue(issues, "last_message_mismatch", cell.cell_id, "last_message.json differs from result.response")
    return thread_id


def _validate_result(
    *, cell: Cell, task: dict[str, str], result: Any, run_dir: Path, issues: list[dict[str, str]]
) -> tuple[dict[str, Any], str] | None:
    if not isinstance(result, dict):
        _issue(issues, "invalid_result", cell.cell_id, "result.json must contain an object")
        return None
    expected_fields = {
        "task_id": cell.task_id,
        "condition": cell.condition,
        "replicate": cell.replicate,
        "category": cell.category,
    }
    for key, expected in expected_fields.items():
        if result.get(key) != expected:
            _issue(issues, "cell_identity_mismatch", cell.cell_id, f"{key}={result.get(key)!r}, expected {expected!r}")
    returncode = result.get("returncode")
    if isinstance(returncode, bool) or not isinstance(returncode, int) or returncode != 0:
        _issue(issues, "nonzero_returncode", cell.cell_id, repr(returncode))
    if result.get("timed_out") is not False:
        _issue(issues, "timed_out", cell.cell_id, repr(result.get("timed_out")))
    if result.get("parse_error") not in ("", None):
        _issue(issues, "response_parse_error", cell.cell_id, str(result.get("parse_error")))
    elapsed = result.get("elapsed_sec")
    if isinstance(elapsed, bool) or not isinstance(elapsed, (int, float)) or not math.isfinite(elapsed) or elapsed < 0:
        _issue(issues, "invalid_elapsed_sec", cell.cell_id, repr(elapsed))
    for field in ("requested_model", "codex_cli_version"):
        if not isinstance(result.get(field), str) or not str(result.get(field)).strip():
            _issue(issues, "missing_execution_identity", cell.cell_id, field)
    command = result.get("command")
    if not isinstance(command, list) or not all(isinstance(item, str) for item in command):
        _issue(issues, "invalid_command_metadata", cell.cell_id, "command must be a string list")
    else:
        expected_message = str((run_dir / "last_message.json").resolve())
        if expected_message not in command:
            _issue(issues, "command_path_mismatch", cell.cell_id, "last_message path is not bound to this cell")
        model = str(result.get("requested_model") or "")
        model_matches = any(
            item == "--model" and index + 1 < len(command) and command[index + 1] == model
            for index, item in enumerate(command)
        )
        if model and not model_matches:
            _issue(issues, "command_model_mismatch", cell.cell_id, model)
    response = result.get("response")
    code = response.get("code") if isinstance(response, dict) else None
    if not isinstance(code, str) or not code.strip():
        _issue(issues, "missing_candidate_code", cell.cell_id, "result.response.code is empty")
        code = ""
    stored = result.get("evaluation")
    if not isinstance(stored, dict):
        _issue(issues, "missing_evaluation", cell.cell_id, "evaluation must be an object")
    elif code:
        recomputed = evaluate_code(code)
        keys = (*ENDPOINTS, "issue_codes", "error_issue_count", "warning_issue_count")
        mismatched = [key for key in keys if stored.get(key) != recomputed.get(key)]
        if mismatched:
            _issue(issues, "evaluation_drift", cell.cell_id, ",".join(mismatched))
    thread_id = _validate_evidence_files(run_dir=run_dir, cell=cell, task=task, result=result, issues=issues)
    return result, thread_id


def load_complete_results(
    *, output_root: Path = DEFAULT_OUTPUT_ROOT, protocol_path: Path = DEFAULT_PROTOCOL, tasks_path: Path = DEFAULT_TASKS
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    plan = load_experiment_plan(protocol_path=Path(protocol_path), tasks_path=Path(tasks_path))
    root = Path(output_root)
    tasks_by_id = {task["id"]: task for task in plan["tasks"]}
    expected_paths: dict[Path, Cell] = {}
    for cell in plan["cells"]:
        path = root / cell.condition / cell.task_id / f"r{cell.replicate:02d}" / "result.json"
        expected_paths[path.resolve()] = cell
    issues: list[dict[str, str]] = []
    observed_paths = sorted((path.resolve() for path in root.rglob("result.json")), key=lambda path: str(path).casefold())
    for path in observed_paths:
        if path not in expected_paths:
            _issue(issues, "unexpected_result", "", str(path.relative_to(root.resolve())))
    rows: list[dict[str, Any]] = []
    for path, cell in expected_paths.items():
        if not path.is_file():
            _issue(issues, "missing_result", cell.cell_id, str(path.relative_to(root.resolve())))
            continue
        try:
            payload = _read_json(path)
        except (OSError, json.JSONDecodeError) as exc:
            _issue(issues, "invalid_result_json", cell.cell_id, str(exc))
            continue
        validated = _validate_result(
            cell=cell,
            task=tasks_by_id[cell.task_id],
            result=payload,
            run_dir=path.parent,
            issues=issues,
        )
        if validated is not None:
            result, thread_id = validated
            rows.append(
                {"cell": cell, "result": result, "result_sha256": _sha256(path), "thread_id": thread_id}
            )
    models = sorted({str(row["result"].get("requested_model") or "") for row in rows}, key=str.casefold)
    versions = sorted({str(row["result"].get("codex_cli_version") or "") for row in rows}, key=str.casefold)
    if len(models) > 1:
        _issue(issues, "mixed_requested_models", "", repr(models))
    if len(versions) > 1:
        _issue(issues, "mixed_codex_cli_versions", "", repr(versions))
    thread_cells: dict[str, list[str]] = {}
    for row in rows:
        thread_id = str(row["thread_id"] or "")
        if thread_id:
            thread_cells.setdefault(thread_id, []).append(row["cell"].cell_id)
    for thread_id, cells in sorted(thread_cells.items(), key=lambda item: item[0].casefold()):
        if len(cells) > 1:
            detail = f"thread_id={thread_id}; cells={sorted(cells, key=str.casefold)!r}"
            for cell_id in cells:
                _issue(issues, "duplicate_thread_id", cell_id, detail)
    if issues:
        issues.sort(key=lambda item: (item["code"], item["cell_id"], item["detail"].casefold()))
        raise ExperimentIntegrityError(issues)
    rows.sort(key=lambda row: row["cell"])
    return plan, rows


def analyze_complete_experiment(
    plan: dict[str, Any], rows: list[dict[str, Any]], *, bootstrap_replicates: int = BOOTSTRAP_REPLICATES,
    bootstrap_seed: int = BOOTSTRAP_SEED
) -> dict[str, Any]:
    conditions = tuple(plan["conditions"])
    if len(rows) != len(plan["cells"]):
        raise ValueError("analysis requires every planned cell")
    confidence = float(plan["protocol"].get("statistics", {}).get("confidence_level", 0.95))
    task_ids = [task["id"] for task in plan["tasks"]]
    draws = cluster_draws(task_ids, max(1, int(bootstrap_replicates)), int(bootstrap_seed))
    binary = {
        endpoint: binary_metrics(
            endpoint=endpoint, rows=rows, conditions=conditions, confidence=confidence,
            draws=draws, replicates=int(plan["replicates"]),
        )
        for endpoint in ENDPOINTS
    }
    secondary_p = {endpoint: binary[endpoint]["exact_mcnemar_run_pair_two_sided_p"] for endpoint in ENDPOINTS if endpoint != PRIMARY_ENDPOINT}
    adjusted = holm_adjust(secondary_p)
    for endpoint, value in adjusted.items():
        binary[endpoint]["holm_adjusted_mcnemar_p"] = value
    manifest = [
        {
            "cell_id": row["cell"].cell_id, "task_id": row["cell"].task_id,
            "category": row["cell"].category, "condition": row["cell"].condition,
            "replicate": row["cell"].replicate, "result_sha256": row["result_sha256"],
            "thread_id": row["thread_id"],
            "elapsed_sec": float(row["result"]["elapsed_sec"]),
            "evaluation": {endpoint: bool(row["result"]["evaluation"][endpoint]) for endpoint in ENDPOINTS},
            "issue_codes": list(row["result"]["evaluation"].get("issue_codes", [])),
        }
        for row in rows
    ]
    manifest_hash = hashlib.sha256(
        json.dumps(manifest, ensure_ascii=True, separators=(",", ":"), sort_keys=True).encode("utf-8")
    ).hexdigest()
    return {
        "artifact_type": "codex_conformance_analysis",
        "schema_version": 1,
        "status": "complete",
        "protocol_sha256": plan["protocol_sha256"],
        "tasks_sha256": plan["tasks_sha256"],
        "input_manifest_sha256": manifest_hash,
        "planned_cell_count": len(plan["cells"]),
        "analyzed_cell_count": len(rows),
        "conditions": list(conditions),
        "task_count": len(task_ids),
        "replicates_per_task_condition": int(plan["replicates"]),
        "execution_identity": {
            "requested_model": rows[0]["result"]["requested_model"],
            "codex_cli_version": rows[0]["result"]["codex_cli_version"],
        },
        "analysis_method": {
            "confidence_level": confidence,
            "effect_direction": f"{conditions[1]} minus {conditions[0]}",
            "pairing_key": ["task_id", "replicate"],
            "cluster_unit": "task_id",
            "bootstrap": {"method": "paired_task_cluster_percentile", "seed": int(bootstrap_seed), "replicates": max(1, int(bootstrap_replicates))},
            "mcnemar": "exact_two_sided_on_task_and_replicate_pairs",
            "secondary_multiplicity": "holm",
            "technical_failure_policy": "fail_closed_without_imputation",
        },
        "binary_endpoints": binary,
        "issue_codes": issue_metrics(rows, conditions),
        "latency": latency_metrics(
            rows=rows, conditions=conditions, confidence=confidence, draws=draws,
            replicates=int(plan["replicates"]),
        ),
        "cell_manifest": manifest,
        "scope_limitations": [
            "The 20 tasks are a fixed purposive corpus, not a probability sample of all strategy-authoring requests.",
            "Wilson intervals treat runs as independent and are descriptive; paired task-cluster bootstrap intervals are the primary uncertainty summaries.",
            "Protocol-specified run-pair McNemar p-values do not model dependence among three replicates of the same task.",
            "The task-majority McNemar analysis is exploratory because that aggregation was not specified in the frozen protocol.",
            "Wall time includes model-provider, network, and scheduling variation and is not isolated control-plane overhead.",
            "Conformance is limited to syntax and the implemented static/security checks; it is not evidence of profitability or runtime correctness.",
        ],
    }


def _integrity_payload(exc: ExperimentIntegrityError, planned: int | None = None) -> dict[str, Any]:
    counts = Counter(item["code"] for item in exc.issues)
    missing = [item for item in exc.issues if item["code"] in MISSING_CODES]
    technical = [item for item in exc.issues if item["code"] in TECHNICAL_CODES]
    integrity = [item for item in exc.issues if item["code"] not in MISSING_CODES | TECHNICAL_CODES]
    return {
        "artifact_type": "codex_conformance_analysis_integrity_failure",
        "schema_version": 1,
        "status": "incomplete",
        "planned_cell_count": planned,
        "issue_count": len(exc.issues),
        "issue_counts": {code: counts[code] for code in sorted(counts, key=str.casefold)},
        "missing": missing,
        "technical_failure": technical,
        "integrity_failure": integrity,
        "issues": exc.issues,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protocol", default=str(DEFAULT_PROTOCOL))
    parser.add_argument("--tasks", default=str(DEFAULT_TASKS))
    parser.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT))
    parser.add_argument("--json-out", default=str(DEFAULT_JSON_OUT))
    parser.add_argument("--bootstrap-replicates", type=int, default=BOOTSTRAP_REPLICATES)
    parser.add_argument("--bootstrap-seed", type=int, default=BOOTSTRAP_SEED)
    args = parser.parse_args(argv)
    plan: dict[str, Any] | None = None
    try:
        plan = load_experiment_plan(protocol_path=Path(args.protocol), tasks_path=Path(args.tasks))
        _loaded_plan, rows = load_complete_results(
            output_root=Path(args.output_root), protocol_path=Path(args.protocol), tasks_path=Path(args.tasks)
        )
        analysis = analyze_complete_experiment(
            plan, rows, bootstrap_replicates=max(1, args.bootstrap_replicates), bootstrap_seed=args.bootstrap_seed
        )
    except ExperimentIntegrityError as exc:
        payload = _integrity_payload(exc, len(plan["cells"]) if plan else None)
        print(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True))
        return 2
    out = Path(args.json_out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(analysis, ensure_ascii=True, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({"status": "complete", "analyzed_cell_count": len(rows), "json_out": str(out)}, ensure_ascii=True, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
