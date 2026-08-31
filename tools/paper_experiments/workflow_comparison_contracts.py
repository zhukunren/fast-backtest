from __future__ import annotations

import dataclasses
import json
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .common import sha256_file


ROOT = Path(__file__).resolve().parents[2]
ARMS = ("jshs", "direct")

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


def load_tasks(protocol: Mapping[str, Any], *, phase: str) -> tuple[WorkflowTask, ...]:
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


def objective_definitions(protocol: Mapping[str, Any]) -> tuple[tuple[str, str, float], ...]:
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
    definitions = objective_definitions(protocol)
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
