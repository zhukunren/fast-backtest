from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import json
import math
import statistics
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .agent_workflow import extract_candidate_source
from .codex_cli_agent_workflow import CodexCliGenerator
from .common import (
    canonical_json_bytes,
    environment_identity,
    git_identity,
    read_json,
    sha256_bytes,
    sha256_file,
    wilson_interval,
    write_json,
)


ROOT = Path(__file__).resolve().parents[2]
ARMS = ("jshs", "direct")
WORKFLOW_REPORT_SCHEMA_VERSION = 1
PREFORMAL_AMENDMENT_PATH = (
    ROOT
    / "tools"
    / "paper_experiments"
    / "protocol_workflow_comparison_amendment_20260813.json"
)


def arm_order_for_pair(task_index: int, repetition: int) -> tuple[str, ...]:
    """Counterbalance which arm runs first across task-repetition pairs."""
    if task_index < 0:
        raise ValueError("task_index must be non-negative")
    if repetition < 1:
        raise ValueError("repetition must be positive")
    offset = (task_index + repetition - 1) % len(ARMS)
    return ARMS[offset:] + ARMS[:offset]


@dataclasses.dataclass(frozen=True, slots=True)
class WorkflowTask:
    task_id: str
    source_path: Path
    source_sha256: str
    source_round: int
    phase: str


def _load_tasks(protocol: Mapping[str, Any], *, phase: str) -> tuple[WorkflowTask, ...]:
    design = protocol.get("design")
    if not isinstance(design, Mapping):
        raise ValueError("workflow protocol has no design")
    raw_tasks = design.get(f"{phase}_tasks")
    if not isinstance(raw_tasks, list) or not raw_tasks:
        raise ValueError(f"workflow protocol has no {phase}_tasks")
    tasks: list[WorkflowTask] = []
    for raw in raw_tasks:
        if not isinstance(raw, Mapping):
            raise ValueError("workflow task must be an object")
        source_path = (ROOT / str(raw["source_path"])).resolve()
        expected_hash = str(raw["source_sha256"])
        if not source_path.is_file():
            raise FileNotFoundError(source_path)
        actual_hash = sha256_file(source_path)
        if actual_hash != expected_hash:
            raise ValueError(
                f"workflow task source hash mismatch: {actual_hash} != {expected_hash}"
            )
        tasks.append(
            WorkflowTask(
                task_id=str(raw["task_id"]),
                source_path=source_path,
                source_sha256=expected_hash,
                source_round=int(raw["source_round"]),
                phase=phase,
            )
        )
    task_ids = [task.task_id for task in tasks]
    if len(task_ids) != len(set(task_ids)):
        raise ValueError("workflow task ids must be unique")
    return tuple(tasks)


def _objective_definitions(protocol: Mapping[str, Any]) -> tuple[tuple[str, str, float], ...]:
    measurement = protocol.get("measurement_contract")
    objectives = measurement.get("objectives") if isinstance(measurement, Mapping) else None
    if not isinstance(objectives, Mapping):
        raise ValueError("workflow protocol has no objectives")
    definitions: list[tuple[str, str, float]] = []
    for name in ("cum_return", "max_drawdown", "actual_segment_win_rate"):
        item = objectives.get(name)
        if not isinstance(item, Mapping):
            raise ValueError(f"workflow protocol has no objective {name}")
        operator = str(item["operator"])
        if operator not in {">", "<"}:
            raise ValueError(f"unsupported objective operator: {operator}")
        definitions.append((name, operator, float(item["threshold"])))
    return tuple(definitions)


def classify_summary(
    summary: Mapping[str, Any],
    *,
    definitions: Sequence[tuple[str, str, float]],
) -> dict[str, Any]:
    if not bool(summary.get("ok")) or str(summary.get("status")) != "completed":
        return {
            "state": "Invalid",
            "valid": False,
            "objective_checks": [],
            "failure_stage": str(summary.get("failure_stage", "")),
            "reason": str(summary.get("reason", "")),
        }
    paper_protocol = summary.get("paper_protocol")
    if not isinstance(paper_protocol, Mapping) or not bool(
        paper_protocol.get("universe_identity_ok")
    ):
        return {
            "state": "Invalid",
            "valid": False,
            "objective_checks": [],
            "failure_stage": "paper_protocol",
            "reason": "fixed universe identity was not verified",
        }
    metrics = summary.get("metrics")
    if not isinstance(metrics, Mapping):
        return {
            "state": "Invalid",
            "valid": False,
            "objective_checks": [],
            "failure_stage": "metrics",
            "reason": "completed run has no metrics object",
        }
    checks: list[dict[str, Any]] = []
    for name, operator, threshold in definitions:
        actual = metrics.get(name)
        try:
            numeric = float(actual)
        except (TypeError, ValueError):
            return {
                "state": "Invalid",
                "valid": False,
                "objective_checks": checks,
                "failure_stage": "metrics",
                "reason": f"metric {name} is missing or non-numeric",
            }
        if not math.isfinite(numeric):
            return {
                "state": "Invalid",
                "valid": False,
                "objective_checks": checks,
                "failure_stage": "metrics",
                "reason": f"metric {name} is non-finite",
            }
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
    state = "Passed" if all(item["passed"] for item in checks) else "Unmet"
    return {
        "state": state,
        "valid": True,
        "objective_checks": checks,
        "failure_stage": "",
        "reason": "",
    }


def _metrics_payload(summary: Mapping[str, Any]) -> dict[str, Any]:
    metrics = summary.get("metrics")
    if not isinstance(metrics, Mapping):
        return {}
    names = (
        "cum_return",
        "max_drawdown",
        "actual_segment_win_rate",
        "actual_segment_trade_count",
        "final_net_value",
        "duration_sec",
    )
    return {name: metrics.get(name) for name in names if name in metrics}


def build_jshs_feedback(
    summary: Mapping[str, Any], classification: Mapping[str, Any]
) -> str:
    static_check = summary.get("static_check")
    contract_check = summary.get("contract_check")
    stages = summary.get("stages")
    payload = {
        "protocol": "JSHS iterative evaluator",
        "state": classification.get("state"),
        "valid": classification.get("valid"),
        "next_action": {
            "Invalid": "Repair the failed implementation stage before using performance.",
            "Unmet": "Revise the valid rule strategy to address every failed objective.",
            "Passed": "Stop; all strict objectives passed.",
        }.get(str(classification.get("state")), "Inspect the evaluation."),
        "objective_checks": classification.get("objective_checks", []),
        "metrics": _metrics_payload(summary),
        "failure": {
            "stage": classification.get("failure_stage", ""),
            "reason": classification.get("reason", ""),
        },
        "static_check": {
            "ok": static_check.get("ok"),
            "blocking_issues": static_check.get("blocking_issues", []),
        }
        if isinstance(static_check, Mapping)
        else {},
        "contract_check": {
            "ok": contract_check.get("ok"),
            "status": contract_check.get("status"),
            "issues": contract_check.get("issues", []),
        }
        if isinstance(contract_check, Mapping)
        else {},
        "stages": stages if isinstance(stages, Mapping) else {},
    }
    return json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True)


def build_direct_feedback(
    summary: Mapping[str, Any], classification: Mapping[str, Any]
) -> str:
    if not bool(classification.get("valid")):
        reason = str(summary.get("reason") or classification.get("reason") or "run failed")
        stage = str(summary.get("failure_stage") or classification.get("failure_stage") or "unknown")
        return (
            "The backtest command did not complete successfully.\n"
            f"Failed stage: {stage}\n"
            f"Error: {reason}"
        )
    metrics = _metrics_payload(summary)
    return "\n".join(
        (
            "The backtest command completed successfully.",
            f"Cumulative return: {float(metrics['cum_return']):.6f}",
            f"Maximum drawdown: {float(metrics['max_drawdown']):.6f}",
            "Completed-trade win rate: "
            f"{float(metrics['actual_segment_win_rate']):.6f}",
            "Completed trades: "
            f"{int(metrics.get('actual_segment_trade_count', 0) or 0)}",
            f"Backtest duration: {float(metrics.get('duration_sec', 0.0) or 0.0):.3f} s",
        )
    )


SYSTEM_PROMPT = """You are revising one deterministic daily A-share rule-strategy module.
Return only the complete replacement module in a single ```python code fence.
You may revise the hypothesis, causal indicators, entry, exit, and ranking rules, but preserve
the module's JSHS panel-strategy interface and six-slot metadata. Use only information available
at or before each row. Every groupby shift or rolling operation must be causal and aligned.
Do not access files, tools, subprocesses, networks, secrets, or external resources."""


def build_prompt(
    *,
    protocol: Mapping[str, Any],
    task: WorkflowTask,
    arm: str,
    iteration: int,
    source: str,
    feedback: str,
) -> str:
    if arm not in ARMS:
        raise ValueError(f"unsupported workflow arm: {arm}")
    definitions = _objective_definitions(protocol)
    objective_lines = "\n".join(
        f"- {name} {operator} {threshold}" for name, operator, threshold in definitions
    )
    feedback_label = (
        "JSHS structured evaluator feedback" if arm == "jshs" else "ordinary backtest output"
    )
    return f"""Task: {task.task_id}
Development iteration: {iteration}
Historical period: 2021-01-01 through 2025-12-31
Universe: the fixed 1,956-stock ChiNext/STAR snapshot supplied by the evaluator
Execution: after-close signals; next-open buys; declared close-price sells; T+1; costs enabled
Strict historical objectives:
{objective_lines}

{feedback_label}:
{feedback}

Revise the current module to improve the joint objective. Do not claim future profitability.

Current module:
```python
{source.rstrip()}
```
"""


def _run_candidate(
    *,
    protocol_path: Path,
    source: str,
    output_dir: Path,
    timeout_sec: float,
    definitions: Sequence[tuple[str, str, float]],
) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=False)
    source_path = output_dir / "candidate.py"
    source_path.write_text(source, encoding="utf-8", newline="\n")
    command = [
        sys.executable,
        "-m",
        "tools.paper_experiments.workflow_comparison_worker",
        "--protocol",
        str(protocol_path),
        "--source",
        str(source_path),
        "--output-dir",
        str(output_dir / "backtest"),
    ]
    started = time.perf_counter()
    try:
        completed = subprocess.run(
            command,
            cwd=ROOT,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            timeout=timeout_sec,
        )
        timed_out = False
        return_code = int(completed.returncode)
        stdout = completed.stdout
        stderr = completed.stderr
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        return_code = -1
        stdout = str(exc.stdout or "")
        stderr = str(exc.stderr or "")
    wall_sec = time.perf_counter() - started
    (output_dir / "stdout.txt").write_text(stdout, encoding="utf-8")
    (output_dir / "stderr.txt").write_text(stderr, encoding="utf-8")
    summary_path = output_dir / "backtest" / "summary.json"
    if summary_path.is_file():
        summary = read_json(summary_path)
    else:
        summary = {
            "ok": False,
            "status": "worker_timeout" if timed_out else "worker_no_summary",
            "reason": (
                f"candidate evaluation exceeded {timeout_sec:.1f} s"
                if timed_out
                else f"candidate worker exited {return_code} without summary.json"
            ),
            "failure_stage": "paper_worker",
        }
    classification = classify_summary(summary, definitions=definitions)
    record = {
        "source_sha256": sha256_bytes(source.encode("utf-8")),
        "command": command,
        "return_code": return_code,
        "timed_out": timed_out,
        "wall_sec": wall_sec,
        "summary_path": str(summary_path),
        "summary_sha256": sha256_file(summary_path) if summary_path.is_file() else "",
        "summary": summary,
        "classification": classification,
    }
    write_json(output_dir / "evaluation.json", record)
    return record


def _parse_failure_evaluation(
    reason: str,
    *,
    failure_stage: str = "candidate_parser",
) -> dict[str, Any]:
    summary = {
        "ok": False,
        "status": (
            "candidate_generation_failed"
            if failure_stage == "candidate_generator"
            else "candidate_parse_failed"
        ),
        "reason": reason,
        "failure_stage": failure_stage,
    }
    return {
        "source_sha256": "",
        "command": [],
        "return_code": -1,
        "timed_out": False,
        "wall_sec": 0.0,
        "summary_path": "",
        "summary_sha256": "",
        "summary": summary,
        "classification": {
            "state": "Invalid",
            "valid": False,
            "objective_checks": [],
            "failure_stage": failure_stage,
            "reason": reason,
        },
    }


def _run_session(
    *,
    protocol: Mapping[str, Any],
    protocol_path: Path,
    task: WorkflowTask,
    arm: str,
    repetition: int,
    initial_evaluation: Mapping[str, Any],
    output_dir: Path,
    provider_base_url: str,
    auth_json: Path | None,
    api_key_env: str,
    codex_executable: str,
) -> dict[str, Any]:
    design = protocol["design"]
    runtime = protocol["codex_cli_runtime"]
    assert isinstance(design, Mapping) and isinstance(runtime, Mapping)
    max_iterations = int(design[f"{task.phase}_max_iterations"])
    max_wall_sec = float(design[f"{task.phase}_max_session_wall_sec"])
    candidate_timeout_sec = float(design["candidate_timeout_sec"])
    definitions = _objective_definitions(protocol)
    output_dir.mkdir(parents=True, exist_ok=True)
    generator = CodexCliGenerator(
        model=str(runtime["model"]),
        reasoning_effort=str(runtime["reasoning_effort"]),
        provider_base_url=provider_base_url,
        audit_dir=output_dir / "cli_calls",
        auth_json=auth_json,
        api_key_env=api_key_env,
        codex_executable=codex_executable,
        timeout_sec=float(runtime["generation_timeout_sec"]),
    )

    source = task.source_path.read_text(encoding="utf-8")
    evaluation: Mapping[str, Any] = initial_evaluation
    iterations: list[dict[str, Any]] = []
    completed_iteration_dirs = sorted(
        output_dir.glob("iteration_*/iteration.json"),
        key=lambda path: path.as_posix().casefold(),
    )
    for expected_iteration, iteration_path in enumerate(
        completed_iteration_dirs, start=1
    ):
        item = read_json(iteration_path)
        if int(item.get("iteration", 0)) != expected_iteration:
            raise ValueError("session checkpoint iterations are not contiguous")
        iterations.append(item)
        evaluation_value = item.get("evaluation")
        if not isinstance(evaluation_value, Mapping):
            raise ValueError("session checkpoint has no evaluation")
        evaluation = evaluation_value
        candidate_path = (
            iteration_path.parent
            / "candidate_evaluation"
            / "candidate.py"
        )
        if candidate_path.is_file():
            candidate_source = candidate_path.read_text(encoding="utf-8")
            expected_hash = str(item.get("candidate_sha256", ""))
            if sha256_bytes(candidate_source.encode("utf-8")) != expected_hash:
                raise ValueError("session checkpoint candidate hash mismatch")
            source = candidate_source
    call_indices = []
    for call_path in (output_dir / "cli_calls").glob("call_*"):
        try:
            call_indices.append(int(call_path.name.split("_", 1)[1]))
        except (IndexError, ValueError):
            continue
    if call_indices:
        generator._call_index = max(call_indices)
    accrued_wall_sec = sum(
        float(item.get("generation", {}).get("wall_sec", 0.0))
        + float(item.get("evaluation", {}).get("wall_sec", 0.0))
        for item in iterations
    )
    started = time.perf_counter()
    stop_reason = "max_iterations"
    checkpoint_passed = False
    checkpoint_generator_failure = False
    if iterations:
        last_state = str(iterations[-1]["evaluation"]["classification"]["state"])
        if last_state == "Passed":
            stop_reason = "first_passage"
            checkpoint_passed = True
        if iterations[-1].get("generation_error") is not None:
            stop_reason = "generator_failure"
            checkpoint_generator_failure = True
    iteration_range = (
        range(0)
        if checkpoint_passed or checkpoint_generator_failure
        else range(len(iterations) + 1, max_iterations + 1)
    )
    for iteration in iteration_range:
        elapsed = accrued_wall_sec + time.perf_counter() - started
        if elapsed >= max_wall_sec:
            stop_reason = "session_wall_budget"
            break
        classification = evaluation.get("classification")
        summary = evaluation.get("summary")
        if not isinstance(classification, Mapping) or not isinstance(summary, Mapping):
            raise ValueError("session evaluation is malformed")
        feedback = (
            build_jshs_feedback(summary, classification)
            if arm == "jshs"
            else build_direct_feedback(summary, classification)
        )
        prompt = build_prompt(
            protocol=protocol,
            task=task,
            arm=arm,
            iteration=iteration,
            source=source,
            feedback=feedback,
        )
        generation_error: dict[str, str] | None = None
        try:
            generation = generator.generate(
                system_prompt=SYSTEM_PROMPT,
                user_prompt=prompt,
            )
        except Exception as exc:
            generation = {
                "raw_output": "",
                "input_tokens": 0,
                "output_tokens": 0,
                "wall_sec": 0.0,
            }
            generation_error = {
                "type": type(exc).__name__,
                "message": str(exc),
            }
        raw_output = str(generation.get("raw_output", ""))
        candidate = extract_candidate_source(raw_output)
        iteration_dir = output_dir / f"iteration_{iteration:02d}"
        if iteration_dir.exists():
            if (iteration_dir / "iteration.json").is_file():
                raise ValueError("completed iteration appeared after checkpoint scan")
            timestamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            abandoned = output_dir / f"_incomplete_iteration_{iteration:02d}_{timestamp}"
            iteration_dir.rename(abandoned)
        iteration_dir.mkdir(parents=True, exist_ok=False)
        (iteration_dir / "prompt.txt").write_text(prompt, encoding="utf-8")
        (iteration_dir / "raw_output.txt").write_text(raw_output, encoding="utf-8")
        if generation_error is not None:
            evaluation = _parse_failure_evaluation(
                generation_error["message"],
                failure_stage="candidate_generator",
            )
            write_json(iteration_dir / "generation_failure.json", evaluation)
        elif candidate:
            evaluation = _run_candidate(
                protocol_path=protocol_path,
                source=candidate,
                output_dir=iteration_dir / "candidate_evaluation",
                timeout_sec=candidate_timeout_sec,
                definitions=definitions,
            )
            source = candidate
        else:
            reason = "model response did not contain a complete strategy module"
            evaluation = _parse_failure_evaluation(reason)
            write_json(iteration_dir / "parse_failure.json", evaluation)
        candidate_classification = evaluation["classification"]
        assert isinstance(candidate_classification, Mapping)
        item = {
            "iteration": iteration,
            "feedback_sha256": sha256_bytes(feedback.encode("utf-8")),
            "prompt_sha256": sha256_bytes(prompt.encode("utf-8")),
            "raw_output_sha256": sha256_bytes(raw_output.encode("utf-8")),
            "candidate_sha256": (
                sha256_bytes(candidate.encode("utf-8")) if candidate else ""
            ),
            "generation": {
                "input_tokens": int(generation.get("input_tokens", 0) or 0),
                "output_tokens": int(generation.get("output_tokens", 0) or 0),
                "wall_sec": float(generation.get("wall_sec", 0.0) or 0.0),
            },
            "generation_error": generation_error,
            "evaluation": evaluation,
        }
        iterations.append(item)
        write_json(iteration_dir / "iteration.json", item)
        state = str(candidate_classification.get("state", "Invalid"))
        print(
            json.dumps(
                {
                    "task": task.task_id,
                    "arm": arm,
                    "repetition": repetition,
                    "iteration": iteration,
                    "state": state,
                },
                ensure_ascii=True,
                sort_keys=True,
            ),
            flush=True,
        )
        if state == "Passed":
            stop_reason = "first_passage"
            break
        if generation_error is not None:
            stop_reason = "generator_failure"
            break
        if time.perf_counter() - started >= max_wall_sec:
            stop_reason = "session_wall_budget"
            break

    wall_sec = accrued_wall_sec + time.perf_counter() - started
    states = [str(item["evaluation"]["classification"]["state"]) for item in iterations]
    success = bool(states and states[-1] == "Passed")
    result = {
        "task_id": task.task_id,
        "task_source_round": task.source_round,
        "task_source_sha256": task.source_sha256,
        "arm": arm,
        "repetition": repetition,
        "success": success,
        "first_attempt_success": bool(states and states[0] == "Passed"),
        "first_passage_iteration": states.index("Passed") + 1 if "Passed" in states else None,
        "iterations_used": len(iterations),
        "valid_candidate_count": sum(state != "Invalid" for state in states),
        "invalid_candidate_count": sum(state == "Invalid" for state in states),
        "stop_reason": stop_reason,
        "infrastructure_failure": stop_reason == "generator_failure",
        "wall_sec": wall_sec,
        "total_input_tokens": sum(item["generation"]["input_tokens"] for item in iterations),
        "total_output_tokens": sum(item["generation"]["output_tokens"] for item in iterations),
        "generator_identity": generator.identity,
        "codex_cli_audit": generator.audit_summary(),
        "iterations": iterations,
        "final_source": source,
        "final_source_sha256": sha256_bytes(source.encode("utf-8")),
    }
    write_json(output_dir / "session.json", result)
    return result


def _arm_summary(sessions: Sequence[Mapping[str, Any]], arm: str) -> dict[str, Any]:
    selected = [item for item in sessions if item.get("arm") == arm]
    successes = [item for item in selected if bool(item.get("success"))]
    pass_count = len(successes)
    total_candidates = sum(int(item.get("iterations_used", 0)) for item in selected)
    valid_candidates = sum(int(item.get("valid_candidate_count", 0)) for item in selected)
    first_passages = [
        int(item["first_passage_iteration"])
        for item in successes
        if item.get("first_passage_iteration") is not None
    ]
    return {
        "arm": arm,
        "session_count": len(selected),
        "pass_count": pass_count,
        "within_budget_pass_rate": pass_count / len(selected) if selected else 0.0,
        "pass_rate_wilson_95": list(wilson_interval(pass_count, len(selected))),
        "one_shot_pass_count": sum(
            bool(item.get("first_attempt_success")) for item in selected
        ),
        "median_first_passage_iteration_successes": (
            statistics.median(first_passages) if first_passages else None
        ),
        "median_session_wall_sec": (
            statistics.median(float(item.get("wall_sec", 0.0)) for item in selected)
            if selected
            else None
        ),
        "candidate_count": total_candidates,
        "valid_candidate_count": valid_candidates,
        "valid_candidate_rate": (
            valid_candidates / total_candidates if total_candidates else 0.0
        ),
        "invalid_candidate_count": total_candidates - valid_candidates,
        "total_input_tokens": sum(int(item.get("total_input_tokens", 0)) for item in selected),
        "total_output_tokens": sum(int(item.get("total_output_tokens", 0)) for item in selected),
    }


def _paired_outcomes(sessions: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    keyed = {
        (str(item["task_id"]), int(item["repetition"]), str(item["arm"])): item
        for item in sessions
    }
    pairs: list[dict[str, Any]] = []
    task_reps = sorted(
        {(key[0], key[1]) for key in keyed},
        key=lambda item: (item[0].casefold(), item[1]),
    )
    for task_id, repetition in task_reps:
        left = keyed.get((task_id, repetition, "jshs"))
        right = keyed.get((task_id, repetition, "direct"))
        if left is None or right is None:
            continue
        pairs.append(
            {
                "task_id": task_id,
                "repetition": repetition,
                "jshs_success": bool(left.get("success")),
                "direct_success": bool(right.get("success")),
                "jshs_first_passage_iteration": left.get("first_passage_iteration"),
                "direct_first_passage_iteration": right.get("first_passage_iteration"),
                "jshs_wall_sec": left.get("wall_sec"),
                "direct_wall_sec": right.get("wall_sec"),
            }
        )
    return {
        "pair_count": len(pairs),
        "jshs_only_pass": sum(
            item["jshs_success"] and not item["direct_success"] for item in pairs
        ),
        "direct_only_pass": sum(
            item["direct_success"] and not item["jshs_success"] for item in pairs
        ),
        "both_pass": sum(
            item["jshs_success"] and item["direct_success"] for item in pairs
        ),
        "neither_pass": sum(
            not item["jshs_success"] and not item["direct_success"] for item in pairs
        ),
        "pairs": pairs,
    }


def run_workflow_comparison(
    *,
    protocol_path: Path,
    output_dir: Path,
    phase: str,
    provider_base_url: str,
    auth_json: Path | None,
    api_key_env: str = "CODEX_API_KEY",
    codex_executable: str = "codex",
) -> dict[str, Any]:
    protocol_path = protocol_path.resolve()
    protocol = read_json(protocol_path)
    protocol_sha256 = sha256_file(protocol_path)
    amendment_identity: dict[str, Any] | None = None
    if phase == "formal":
        amendment = read_json(PREFORMAL_AMENDMENT_PATH)
        if str(amendment.get("base_protocol_sha256", "")) != protocol_sha256:
            raise ValueError("preformal amendment does not identify the supplied protocol")
        amendment_identity = {
            "path": str(PREFORMAL_AMENDMENT_PATH),
            "sha256": sha256_file(PREFORMAL_AMENDMENT_PATH),
            "amendment_id": str(amendment.get("amendment_id", "")),
            "recorded_at": str(amendment.get("recorded_at", "")),
        }
    tasks = _load_tasks(protocol, phase=phase)
    design = protocol["design"]
    runtime = protocol["codex_cli_runtime"]
    assert isinstance(design, Mapping) and isinstance(runtime, Mapping)
    repetitions = int(design[f"{phase}_repetitions"])
    provider_hash = sha256_bytes(provider_base_url.rstrip("/").encode("utf-8"))
    if provider_hash != str(runtime["provider_base_url_sha256"]):
        raise ValueError("provider base URL does not match the frozen protocol hash")

    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    definitions = _objective_definitions(protocol)
    initial_evaluations: dict[str, dict[str, Any]] = {}
    for task in tasks:
        task_root = output_dir / "tasks" / task.task_id
        evaluation_path = task_root / "initial_evaluation" / "evaluation.json"
        if evaluation_path.is_file():
            evaluation = read_json(evaluation_path)
        else:
            evaluation = _run_candidate(
                protocol_path=protocol_path,
                source=task.source_path.read_text(encoding="utf-8"),
                output_dir=task_root / "initial_evaluation",
                timeout_sec=float(design["candidate_timeout_sec"]),
                definitions=definitions,
            )
        initial_evaluations[task.task_id] = evaluation

    sessions: list[dict[str, Any]] = []
    execution_order: list[dict[str, Any]] = []
    for task_index, task in enumerate(tasks):
        for repetition in range(1, repetitions + 1):
            arm_order = arm_order_for_pair(task_index, repetition)
            execution_order.append(
                {
                    "task_id": task.task_id,
                    "repetition": repetition,
                    "arms": list(arm_order),
                }
            )
            for arm in arm_order:
                session_root = (
                    output_dir
                    / "sessions"
                    / task.task_id
                    / f"repetition_{repetition:02d}"
                    / arm
                )
                session_path = session_root / "session.json"
                if session_path.is_file():
                    session = read_json(session_path)
                else:
                    session = _run_session(
                        protocol=protocol,
                        protocol_path=protocol_path,
                        task=task,
                        arm=arm,
                        repetition=repetition,
                        initial_evaluation=initial_evaluations[task.task_id],
                        output_dir=session_root,
                        provider_base_url=provider_base_url,
                        auth_json=auth_json,
                        api_key_env=api_key_env,
                        codex_executable=codex_executable,
                    )
                sessions.append(session)

    failures: list[str] = []
    expected_sessions = len(tasks) * repetitions * len(ARMS)
    if len(sessions) != expected_sessions:
        failures.append(f"session count mismatch: {len(sessions)} != {expected_sessions}")
    for task in tasks:
        state = str(initial_evaluations[task.task_id]["classification"]["state"])
        if state != "Unmet":
            failures.append(f"task {task.task_id} initial state is {state}, expected Unmet")
    for session in sessions:
        audit = session.get("codex_cli_audit")
        if not isinstance(audit, Mapping):
            failures.append("session has no Codex CLI audit")
            continue
        if int(audit.get("call_count", -1)) != int(session.get("iterations_used", -2)):
            failures.append("Codex call count does not match iterations used")
        returncode_failures = int(audit.get("returncode_failures", 0))
        if returncode_failures:
            failures.append(
                f"session contains {returncode_failures} failed Codex generation call(s)"
            )
        if not bool(audit.get("tool_free")):
            failures.append("Codex session completed unexpected tool items")
        if bool(session.get("infrastructure_failure")) or str(
            session.get("stop_reason", "")
        ) == "generator_failure":
            failures.append("session ended because the candidate generator failed")

    normalized_sessions = [
        {
            "task_id": item["task_id"],
            "arm": item["arm"],
            "repetition": item["repetition"],
            "success": item["success"],
            "first_attempt_success": item["first_attempt_success"],
            "first_passage_iteration": item["first_passage_iteration"],
            "iterations_used": item["iterations_used"],
            "valid_candidate_count": item["valid_candidate_count"],
            "invalid_candidate_count": item["invalid_candidate_count"],
            "stop_reason": item["stop_reason"],
            "final_source_sha256": item["final_source_sha256"],
        }
        for item in sessions
    ]
    report = {
        "schema_version": WORKFLOW_REPORT_SCHEMA_VERSION,
        "experiment_id": str(protocol["experiment_id"]),
        "phase": phase,
        "protocol_path": str(protocol_path),
        "protocol_sha256": protocol_sha256,
        "preformal_amendment": amendment_identity,
        "task_manifest": [dataclasses.asdict(task) | {"source_path": str(task.source_path)} for task in tasks],
        "environment": environment_identity(),
        "git": git_identity(ROOT),
        "provider_base_url_sha256": provider_hash,
        "arm_order": {
            "rule": "alternate first arm by (zero-based task index + repetition - 1) modulo two",
            "pairs": execution_order,
        },
        "implementation_identity": {
            "runner_path": "tools/paper_experiments/workflow_comparison.py",
            "runner_sha256": sha256_file(Path(__file__).resolve()),
            "worker_path": "tools/paper_experiments/workflow_comparison_worker.py",
            "worker_sha256": sha256_file(
                Path(__file__).with_name("workflow_comparison_worker.py")
            ),
            "codex_adapter_path": "tools/paper_experiments/codex_cli_agent_workflow.py",
            "codex_adapter_sha256": sha256_file(
                Path(__file__).with_name("codex_cli_agent_workflow.py")
            ),
        },
        "arm_summaries": [_arm_summary(sessions, arm) for arm in ARMS],
        "paired_outcomes": _paired_outcomes(sessions),
        "normalized_sessions_sha256": sha256_bytes(
            canonical_json_bytes(normalized_sessions)
        ),
        "initial_evaluations": initial_evaluations,
        "sessions": sessions,
        "validation_failures": failures,
        "valid": not failures,
    }
    write_json(output_dir / "report.json", report)
    return report


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protocol", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--phase", choices=("pilot", "formal"), required=True)
    parser.add_argument("--provider-base-url", required=True)
    parser.add_argument("--auth-json", type=Path)
    parser.add_argument("--api-key-env", default="CODEX_API_KEY")
    parser.add_argument("--codex-executable", default="codex")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(list(argv) if argv is not None else None)
    report = run_workflow_comparison(
        protocol_path=args.protocol,
        output_dir=args.output_dir,
        phase=args.phase,
        provider_base_url=args.provider_base_url,
        auth_json=args.auth_json,
        api_key_env=args.api_key_env,
        codex_executable=args.codex_executable,
    )
    print(
        json.dumps(
            {
                "valid": report["valid"],
                "phase": report["phase"],
                "arm_summaries": report["arm_summaries"],
                "output_dir": str(args.output_dir.resolve()),
            },
            ensure_ascii=True,
            sort_keys=True,
        )
    )
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
