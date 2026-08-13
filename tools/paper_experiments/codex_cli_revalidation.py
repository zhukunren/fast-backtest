from __future__ import annotations

from pathlib import Path

from .agent_workflow import build_agent_tasks, build_feedback, evaluate_candidate
from .common import (
    canonical_json_bytes,
    git_identity,
    read_json,
    sha256_bytes,
    sha256_file,
    write_json,
)


def revalidate_codex_candidates(
    *, report_path: Path, output_path: Path
) -> dict[str, object]:
    report_path = Path(report_path).resolve()
    report = read_json(report_path)
    tasks = {task.task_id: task for task in build_agent_tasks()}
    failures: list[str] = []
    records: list[dict[str, object]] = []
    raw_sessions = report.get("sessions", [])
    sessions = raw_sessions if isinstance(raw_sessions, list) else []
    for session in sessions:
        if not isinstance(session, dict):
            failures.append("agent report contains a non-object session")
            continue
        task_id = str(session.get("task_id", ""))
        arm = str(session.get("arm", ""))
        task = tasks.get(task_id)
        if task is None:
            failures.append(f"unknown task: {task_id}")
            continue
        if task.identity != str(session.get("task_sha256", "")):
            failures.append(f"task identity mismatch: {task_id}")
        source = str(session.get("final_source", ""))
        oracle = evaluate_candidate(task, source)
        feedback = build_feedback(source, arm=arm)
        record = {
            "task_id": task_id,
            "arm": arm,
            "candidate_sha256": sha256_bytes(source.encode("utf-8")),
            "oracle_passed": bool(oracle.get("passed", False)),
            "feedback_status": str(feedback.get("status", "")),
            "failures": oracle.get("failures", []),
        }
        records.append(record)
        if not record["oracle_passed"]:
            failures.append(f"hidden oracle failed: {task_id}/{arm}")
        if record["feedback_status"] != "pass":
            failures.append(f"feedback failed: {task_id}/{arm}")
    source = git_identity()
    if bool(source.get("dirty")):
        failures.append("revalidation source worktree is dirty")
    payload: dict[str, object] = {
        "schema_version": 1,
        "purpose": (
            "revalidate externally generated candidates against this source tree"
        ),
        "source": source,
        "generation_report_sha256": sha256_file(report_path),
        "task_manifest_sha256": str(report.get("task_manifest_sha256", "")),
        "session_count": len(records),
        "all_oracles_passed": all(item["oracle_passed"] for item in records),
        "all_feedback_passed": all(
            item["feedback_status"] == "pass" for item in records
        ),
        "records_sha256": sha256_bytes(canonical_json_bytes(records)),
        "records": records,
        "validation_failures": failures,
        "valid": not failures,
    }
    write_json(output_path, payload)
    return payload


__all__ = ["revalidate_codex_candidates"]
