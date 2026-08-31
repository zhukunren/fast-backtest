from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import json
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .agent_workflow import extract_candidate_source
from .codex_cli_agent_workflow import CodexCliGenerator
from . import workflow_comparison_candidate as workflow_candidate
from . import workflow_comparison_contracts as workflow_contracts
from . import workflow_comparison_reports as workflow_reports
from .common import (
    canonical_json_bytes,
    environment_identity,
    git_identity,
    read_json,
    sha256_bytes,
    sha256_file,
    write_json,
)


ROOT = Path(__file__).resolve().parents[2]
ARMS = workflow_contracts.ARMS
WORKFLOW_REPORT_SCHEMA_VERSION = 1
PREFORMAL_AMENDMENT_PATH = (
    ROOT
    / "tools"
    / "paper_experiments"
    / "protocol_workflow_comparison_amendment_20260813.json"
)




def _run_session(
    *,
    protocol: Mapping[str, Any],
    protocol_path: Path,
    task: workflow_contracts.WorkflowTask,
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
    definitions = workflow_contracts.objective_definitions(protocol)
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
            workflow_contracts.build_jshs_feedback(summary, classification)
            if arm == "jshs"
            else workflow_contracts.build_direct_feedback(summary, classification)
        )
        prompt = workflow_contracts.build_prompt(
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
                system_prompt=workflow_contracts.SYSTEM_PROMPT,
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
            evaluation = workflow_candidate.parse_failure_evaluation(
                generation_error["message"],
                failure_stage="candidate_generator",
            )
            write_json(iteration_dir / "generation_failure.json", evaluation)
        elif candidate:
            evaluation = workflow_candidate.run_candidate(
                protocol_path=protocol_path,
                source=candidate,
                output_dir=iteration_dir / "candidate_evaluation",
                timeout_sec=candidate_timeout_sec,
                definitions=definitions,
            )
            source = candidate
        else:
            reason = "model response did not contain a complete strategy module"
            evaluation = workflow_candidate.parse_failure_evaluation(reason)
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
    tasks = workflow_contracts.load_tasks(protocol, phase=phase)
    design = protocol["design"]
    runtime = protocol["codex_cli_runtime"]
    assert isinstance(design, Mapping) and isinstance(runtime, Mapping)
    repetitions = int(design[f"{phase}_repetitions"])
    provider_hash = sha256_bytes(provider_base_url.rstrip("/").encode("utf-8"))
    if provider_hash != str(runtime["provider_base_url_sha256"]):
        raise ValueError("provider base URL does not match the frozen protocol hash")

    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    definitions = workflow_contracts.objective_definitions(protocol)
    initial_evaluations: dict[str, dict[str, Any]] = {}
    for task in tasks:
        task_root = output_dir / "tasks" / task.task_id
        evaluation_path = task_root / "initial_evaluation" / "evaluation.json"
        if evaluation_path.is_file():
            evaluation = read_json(evaluation_path)
        else:
            evaluation = workflow_candidate.run_candidate(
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
            arm_order = workflow_contracts.arm_order_for_pair(task_index, repetition)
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
        "arm_summaries": [workflow_reports.arm_summary(sessions, arm) for arm in ARMS],
        "paired_outcomes": workflow_reports.paired_outcomes(sessions),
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
