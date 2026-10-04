"""Orchestration facade for matched-budget ESWA experiments."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Sequence

from .dsl import DEFAULT_GRAMMAR, validate_grammar
from .protocol import ExperimentProtocol, ProtocolError, load_protocol
from .runner_execution import SearchContext, run_search
from .runner_support import _input_identity
from .trajectory import TrajectoryWriter

RUNNER_SCHEMA_VERSION = 1


def build_execution_plan(protocol: ExperimentProtocol, *, objective_limit: int | None = None) -> dict[str, Any]:
    conditions = protocol.payload["conditions"]
    objectives = protocol.payload["objectives"]
    objective_count = len(objectives) if objective_limit is None else min(int(objective_limit), len(objectives))
    run_count = len(conditions) * objective_count * protocol.replicates
    max_budget = max(protocol.budgets)
    max_retries = int(protocol.payload["accounting"].get("max_api_retries", 0))
    return {
        "schema_version": RUNNER_SCHEMA_VERSION,
        "protocol_id": protocol.protocol_id,
        "experiment_id": protocol.experiment_id,
        "protocol_sha256": protocol.protocol_sha256,
        "conditions": len(conditions),
        "objectives": objective_count,
        "replicates": protocol.replicates,
        "budgets": list(protocol.budgets),
        "search_runs": run_count,
        "candidate_evaluations_at_max_budget": run_count * max_budget,
        "candidate_attempts_upper_bound": run_count * max_budget * max(3, max_retries + 2),
        "budget_summary_rows": run_count * len(protocol.budgets),
        "accounting_unit": protocol.payload["accounting"]["unit"],
    }


def run_experiment(
    protocol_path: str | Path,
    output_dir: str | Path,
    *,
    plan_only: bool = False,
    objective_limit: int | None = None,
    external_command: Sequence[str] | str | None = None,
) -> dict[str, Any]:
    protocol_file = Path(protocol_path).expanduser().resolve()
    resolved_protocol = load_protocol(protocol_file)
    output = Path(output_dir).expanduser().resolve()
    if objective_limit is not None and resolved_protocol.role == "formal":
        raise ProtocolError("objective_limit is allowed only for pilot protocols")
    if objective_limit is not None and objective_limit < 1:
        raise ProtocolError("objective_limit must be positive")
    plan = build_execution_plan(resolved_protocol, objective_limit=objective_limit)
    if objective_limit is not None:
        plan["objectives_limited_to"] = min(objective_limit, len(resolved_protocol.payload["objectives"]))
    output.mkdir(parents=True, exist_ok=True)
    if not plan_only and any(
        (output / name).exists()
        for name in ("trajectory.jsonl", "budget_results.jsonl", "run_summaries.jsonl", "execution_status.json")
    ):
        raise ProtocolError(f"experiment output already contains evidence; use a new directory: {output}")
    (output / "resolved_protocol.json").write_text(
        json.dumps(
            {"protocol": resolved_protocol.to_dict(), "protocol_sha256": resolved_protocol.protocol_sha256},
            ensure_ascii=True,
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    (output / "execution_plan.json").write_text(
        json.dumps(plan, ensure_ascii=True, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    if plan_only:
        return {**plan, "status": "planned"}

    try:
        identity, codes = _input_identity(resolved_protocol, protocol_file)
        grammar = validate_grammar(resolved_protocol.payload.get("grammar") or DEFAULT_GRAMMAR)
    except ProtocolError as exc:
        payload = {**plan, "status": "blocked", "reason": str(exc)}
        (output / "execution_status.json").write_text(
            json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        return payload

    objectives = list(resolved_protocol.payload["objectives"])
    if objective_limit is not None:
        objectives = objectives[:objective_limit]
    counts = {"runs": 0, "candidate_evaluations": 0, "invalid_candidates": 0, "completed_candidates": 0}
    context = SearchContext(
        protocol=resolved_protocol,
        protocol_file=protocol_file,
        output=output,
        identity=identity,
        codes=codes,
        grammar=grammar,
        trajectory=TrajectoryWriter(output / "trajectory.jsonl"),
        budget_path=output / "budget_results.jsonl",
        run_path=output / "run_summaries.jsonl",
        counts=counts,
        external_command=external_command,
    )
    run_search(context, objectives)

    result = {**plan, "status": "completed", "input_identity": identity, "universe_count": len(codes), "counts": counts}
    (output / "execution_status.json").write_text(
        json.dumps(result, ensure_ascii=True, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8"
    )
    return result


__all__ = ["RUNNER_SCHEMA_VERSION", "build_execution_plan", "run_experiment"]
