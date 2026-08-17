from __future__ import annotations

import argparse
import difflib
import json
import statistics
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from .common import ROOT, read_json, sha256_bytes, sha256_file, write_json


DEFAULT_PROTOCOL = Path(__file__).with_name(
    "protocol_workflow_trace_audit_20260814.json"
)
SNAPSHOT_PROTOCOL = ROOT / "reproduction" / "protocol_workflow_trace_audit.json"


def _resolve_repo_path(value: object) -> Path:
    path = (ROOT / str(value)).resolve()
    try:
        path.relative_to(ROOT.resolve())
    except ValueError as exc:
        raise ValueError(f"audit input is outside the repository: {path}") from exc
    return path


def _parse_timestamp(value: object) -> datetime:
    text = str(value).strip().replace("Z", "+00:00")
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        raise ValueError(f"timestamp has no timezone: {value!r}")
    return parsed


def _verify_file(path: Path, expected_sha256: object) -> str:
    if not path.is_file():
        raise FileNotFoundError(path)
    actual = sha256_file(path)
    if actual != str(expected_sha256).lower():
        raise ValueError(f"SHA-256 mismatch for {path}: {actual}")
    return actual


def _objective_state(
    summary: Mapping[str, Any], objectives: Sequence[Mapping[str, Any]]
) -> str:
    if not bool(summary.get("ok")) or str(summary.get("status")) != "completed":
        return "Invalid"
    metrics = summary.get("metrics")
    if not isinstance(metrics, Mapping):
        return "Invalid"
    passed: list[bool] = []
    for objective in objectives:
        name = str(objective["name"])
        operator = str(objective["operator"])
        threshold = float(objective["threshold"])
        try:
            actual = float(metrics[name])
        except (KeyError, TypeError, ValueError):
            return "Invalid"
        if operator == ">":
            passed.append(actual > threshold)
        elif operator == "<":
            passed.append(actual < threshold)
        else:
            raise ValueError(f"unsupported objective operator: {operator}")
    return "Passed" if all(passed) else "Unmet"


def _line_delta(left: str, right: str) -> dict[str, int]:
    left_lines = left.splitlines()
    right_lines = right.splitlines()
    added = 0
    deleted = 0
    for tag, left_start, left_end, right_start, right_end in difflib.SequenceMatcher(
        None, left_lines, right_lines, autojunk=False
    ).get_opcodes():
        if tag in {"replace", "delete"}:
            deleted += left_end - left_start
        if tag in {"replace", "insert"}:
            added += right_end - right_start
    return {
        "added_lines": added,
        "deleted_lines": deleted,
        "changed_lines": added + deleted,
    }


def _message_text(payload: Mapping[str, Any]) -> str:
    content = payload.get("content")
    if not isinstance(content, list):
        return ""
    parts: list[str] = []
    for item in content:
        if not isinstance(item, Mapping):
            continue
        value = item.get("text", item.get("input_text", ""))
        if isinstance(value, str):
            parts.append(value)
    return " ".join(parts).strip()


def categorize_user_message(text: str, session_spec: Mapping[str, Any]) -> str:
    normalized = " ".join(text.split())
    continuations = {
        " ".join(str(item).split())
        for item in session_spec.get("continuation_messages", [])
    }
    if normalized in continuations:
        return "continuation"
    prefixes = tuple(
        str(item) for item in session_spec.get("injected_context_prefixes", [])
    )
    if text.lstrip().startswith(prefixes):
        return "injected_context"
    return "substantive"


def _audit_session(
    path: Path,
    *,
    expected_sha256: str,
    start: datetime,
    end: datetime,
    session_spec: Mapping[str, Any],
    goal_text: str,
) -> dict[str, Any]:
    actual_sha256 = _verify_file(path, expected_sha256)
    events: list[dict[str, Any]] = []
    goal_events_before_window = 0
    goal_hashes: set[str] = set()
    malformed_lines = 0
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                malformed_lines += 1
                continue
            if not isinstance(item, Mapping):
                continue
            payload = item.get("payload")
            if not isinstance(payload, Mapping):
                continue
            if not (
                item.get("type") == "response_item"
                and payload.get("type") == "message"
                and payload.get("role") == "user"
            ):
                continue
            timestamp = _parse_timestamp(item.get("timestamp"))
            text = _message_text(payload)
            if timestamp < start and goal_text and goal_text in text:
                goal_events_before_window += 1
                goal_hashes.add(sha256_bytes(text.encode("utf-8")))
            if not (start <= timestamp <= end):
                continue
            events.append(
                {
                    "line_number": line_number,
                    "timestamp": timestamp.isoformat(),
                    "category": categorize_user_message(text, session_spec),
                    "character_count": len(text),
                    "text_sha256": sha256_bytes(text.encode("utf-8")),
                }
            )
    category_counts = Counter(item["category"] for item in events)
    return {
        "status": "audited",
        "filename": path.name,
        "sha256": actual_sha256,
        "raw_session_is_shareable": bool(
            session_spec.get("raw_session_is_shareable", False)
        ),
        "malformed_jsonl_lines": malformed_lines,
        "candidate_window_user_message_events": len(events),
        "candidate_window_categories": {
            name: int(category_counts.get(name, 0))
            for name in ("substantive", "continuation", "injected_context")
        },
        "candidate_window_events": events,
        "matching_goal_message_events_before_window": goal_events_before_window,
        "unique_matching_goal_message_hashes_before_window": len(goal_hashes),
        "message_text_in_report": False,
        "interpretation": (
            "The case is human-supervised, not a zero-intervention autonomous session. "
            "Message-event counts do not measure active human labor."
        ),
    }


def audit_workflow_trace(
    *,
    protocol_path: Path = DEFAULT_PROTOCOL,
    session_jsonl: Path | None = None,
) -> dict[str, Any]:
    protocol_path = protocol_path.resolve()
    if protocol_path == DEFAULT_PROTOCOL.resolve() and SNAPSHOT_PROTOCOL.is_file():
        default_spec = read_json(protocol_path).get("inputs", {}).get("trace", {})
        default_trace = (
            _resolve_repo_path(default_spec.get("path"))
            if isinstance(default_spec, Mapping) and default_spec.get("path")
            else None
        )
        if default_trace is None or not default_trace.is_file():
            protocol_path = SNAPSHOT_PROTOCOL.resolve()
    audit_protocol = read_json(protocol_path)
    inputs = audit_protocol.get("inputs")
    if not isinstance(inputs, Mapping):
        raise ValueError("audit protocol has no inputs")

    longitudinal_spec = inputs.get("longitudinal_protocol")
    trace_spec = inputs.get("trace")
    if not isinstance(longitudinal_spec, Mapping) or not isinstance(
        trace_spec, Mapping
    ):
        raise ValueError("audit protocol input specifications are malformed")
    longitudinal_path = _resolve_repo_path(longitudinal_spec["path"])
    trace_path = _resolve_repo_path(trace_spec["path"])
    iteration_root = _resolve_repo_path(inputs["iteration_root"])
    longitudinal_sha256 = _verify_file(
        longitudinal_path, longitudinal_spec["sha256"]
    )
    trace_sha256 = _verify_file(trace_path, trace_spec["sha256"])

    longitudinal = read_json(longitudinal_path)
    trace = read_json(trace_path)
    records = trace.get("records")
    objectives = longitudinal.get("measurement_contract", {}).get("objectives")
    if not isinstance(records, list) or not isinstance(objectives, list):
        raise ValueError("longitudinal trace or objectives are malformed")
    expected_candidates = int(trace_spec["expected_candidates"])
    if len(records) != expected_candidates:
        raise ValueError(
            f"expected {expected_candidates} candidates, found {len(records)}"
        )

    states: list[str] = []
    source_hashes: list[str] = []
    sources: list[str] = []
    backtest_wall: list[float] = []
    starts: list[datetime] = []
    completions: list[datetime] = []
    iteration_rows: list[dict[str, Any]] = []
    for expected_iteration, raw_record in enumerate(records, start=1):
        if not isinstance(raw_record, Mapping):
            raise ValueError("trace record must be an object")
        iteration = int(raw_record.get("iteration", 0))
        if iteration != expected_iteration:
            raise ValueError("trace iterations are not contiguous")
        iteration_dir = iteration_root / f"iteration_{iteration:04d}"
        source_path = iteration_dir / "strategy.py"
        summary_path = iteration_dir / "run_output" / "summary.json"
        source_sha256 = sha256_file(source_path)
        summary_sha256 = sha256_file(summary_path)
        if source_sha256 != str(raw_record.get("source_sha256")):
            raise ValueError(f"source identity mismatch at iteration {iteration}")
        if summary_sha256 != str(raw_record.get("summary_sha256")):
            raise ValueError(f"summary identity mismatch at iteration {iteration}")
        summary = raw_record.get("summary")
        if not isinstance(summary, Mapping):
            raise ValueError(f"missing summary at iteration {iteration}")
        state = _objective_state(summary, objectives)
        if state != str(raw_record.get("classification")):
            raise ValueError(f"classification mismatch at iteration {iteration}")
        start = _parse_timestamp(raw_record["started_at_utc"])
        completion = _parse_timestamp(raw_record["completed_at_utc"])
        wall_sec = float(raw_record["wall_sec"])
        if completion <= start or wall_sec <= 0:
            raise ValueError(f"invalid timing at iteration {iteration}")
        sources.append(source_path.read_text(encoding="utf-8"))
        source_hashes.append(source_sha256)
        states.append(state)
        starts.append(start)
        completions.append(completion)
        backtest_wall.append(wall_sec)
        metrics = summary.get("metrics", {})
        iteration_rows.append(
            {
                "iteration": iteration,
                "state": state,
                "source_sha256": source_sha256,
                "started_at": start.isoformat(),
                "completed_at": completion.isoformat(),
                "backtest_wall_sec": wall_sec,
                "cum_return": float(metrics["cum_return"]),
                "max_drawdown": float(metrics["max_drawdown"]),
                "actual_segment_win_rate": float(
                    metrics["actual_segment_win_rate"]
                ),
            }
        )

    passed_indices = [index + 1 for index, state in enumerate(states) if state == "Passed"]
    if passed_indices != [expected_candidates]:
        raise ValueError(f"unexpected Passed positions: {passed_indices}")
    source_transitions: list[dict[str, Any]] = []
    for index, (left, right) in enumerate(zip(sources, sources[1:]), start=1):
        source_transitions.append(
            {
                "from_iteration": index,
                "to_iteration": index + 1,
                **_line_delta(left, right),
            }
        )

    calendar_span_sec = (completions[-1] - starts[0]).total_seconds()
    total_backtest_wall_sec = sum(backtest_wall)
    inter_candidate_gap_sec = sum(
        (starts[index] - completions[index - 1]).total_seconds()
        for index in range(1, len(starts))
    )
    state_counts = Counter(states)
    workflow = {
        "candidate_count": len(records),
        "source_revision_count": len(source_transitions),
        "unique_source_count": len(set(source_hashes)),
        "all_sources_unique": len(set(source_hashes)) == len(source_hashes),
        "state_counts": {
            state: int(state_counts.get(state, 0))
            for state in ("Invalid", "Unmet", "Passed")
        },
        "valid_candidate_rate": (
            state_counts.get("Unmet", 0) + state_counts.get("Passed", 0)
        )
        / len(states),
        "first_passage_iteration": passed_indices[0],
        "first_candidate_started_at": starts[0].isoformat(),
        "first_passage_completed_at": completions[-1].isoformat(),
        "candidate_window_calendar_sec": calendar_span_sec,
        "recorded_backtest_wall_total_sec": total_backtest_wall_sec,
        "recorded_backtest_wall_median_sec": statistics.median(backtest_wall),
        "inter_candidate_gap_total_sec": inter_candidate_gap_sec,
        "recorded_backtest_share_of_calendar_span": (
            total_backtest_wall_sec / calendar_span_sec
        ),
        "candidates_per_calendar_hour": len(records) / (calendar_span_sec / 3600.0),
        "source_transition_line_changes": source_transitions,
        "iteration_records": iteration_rows,
    }

    session_spec = audit_protocol.get("session_audit")
    if not isinstance(session_spec, Mapping):
        raise ValueError("audit protocol has no session_audit specification")
    if session_jsonl is None:
        session_audit: dict[str, Any] = {
            "status": "not_supplied",
            "interpretation": "Trace integrity is valid; human-message categories were not re-audited.",
        }
    else:
        session_audit = _audit_session(
            session_jsonl.resolve(),
            expected_sha256=str(session_spec["expected_sha256"]),
            start=starts[0],
            end=completions[-1],
            session_spec=session_spec,
            goal_text=str(longitudinal.get("user_request_verbatim", "")),
        )

    report = {
        "schema_version": 1,
        "experiment_id": str(audit_protocol["experiment_id"]),
        "valid": True,
        "audit_type": str(audit_protocol["audit_type"]),
        "identities": {
            "audit_protocol_sha256": sha256_file(protocol_path),
            "longitudinal_protocol_sha256": longitudinal_sha256,
            "trace_sha256": trace_sha256,
        },
        "workflow_observations": workflow,
        "session_audit": session_audit,
        "measurement_availability": audit_protocol["measurement_availability"],
        "claim_boundary": audit_protocol["claim_boundary"],
    }
    return report


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument("--protocol", type=Path, default=DEFAULT_PROTOCOL)
    parser.add_argument("--session-jsonl", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    report = audit_workflow_trace(
        protocol_path=args.protocol.resolve(),
        session_jsonl=args.session_jsonl,
    )
    write_json(args.output.resolve(), report)
    print(json.dumps(report, ensure_ascii=True, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
