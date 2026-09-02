"""Candidate evaluation loop for the ESWA matched-budget runner."""
from __future__ import annotations

import json
import random
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from .dsl import compile_strategy
from .objectives import ObjectiveSpec, evaluate_objectives
from .operators import CandidateProposal, OperatorError, build_operator
from .protocol import ExperimentProtocol, ProtocolError, resolve_protocol_file
from .runner_support import (
    _engine_overrides,
    _event_for_error,
    _feedback,
    _load_curve_metrics,
    _operator_identity,
    _seed,
    _sha256_file,
    _slug,
)
from .trajectory import TrajectoryEvent, TrajectoryWriter


@dataclass(slots=True)
class SearchContext:
    protocol: ExperimentProtocol
    protocol_file: Path
    output: Path
    identity: Mapping[str, Any]
    codes: tuple[str, ...]
    grammar: Mapping[str, Any]
    trajectory: TrajectoryWriter
    budget_path: Path
    run_path: Path
    counts: dict[str, int]
    external_command: Sequence[str] | str | None = None


def _append_jsonl(path: Path, payload: Mapping[str, Any]) -> None:
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=True, sort_keys=True) + "\n")


def _write_budget_row(
    context: SearchContext,
    *,
    objective_id: str,
    run_id: str,
    condition_id: str,
    replicate: int,
    budget: int,
    attempts: int,
    best: Mapping[str, Any] | None,
    status: str,
) -> None:
    _append_jsonl(
        context.budget_path,
        {
            "protocol_sha256": context.protocol.protocol_sha256,
            "run_id": run_id,
            "objective_id": objective_id,
            "condition": condition_id,
            "replicate": replicate,
            "budget": budget,
            "candidate_evaluations": budget,
            "attempts": attempts,
            "success": bool(best and best.get("passed")),
            "best_gap": None if best is None else best["gap"],
            "best_candidate": None if best is None else best["candidate"],
            "best_candidate_source_sha256": None if best is None else best["source_sha256"],
            "status": status,
        },
    )


def _write_run_summary(
    context: SearchContext,
    *,
    objective_id: str,
    run_id: str,
    condition_id: str,
    replicate: int,
    best: Mapping[str, Any] | None,
    consumed_budget: int,
    attempts: int,
    first_success_budget: int | None,
) -> None:
    max_budget = max(context.protocol.budgets)
    _append_jsonl(
        context.run_path,
        {
            "protocol_sha256": context.protocol.protocol_sha256,
            "run_id": run_id,
            "objective_id": objective_id,
            "condition": condition_id,
            "replicate": replicate,
            "seed": _seed(int(context.protocol.payload["seed"]), objective_id, condition_id, replicate),
            "first_success_budget": first_success_budget,
            "best_gap_at_max_budget": None if best is None else best["gap"],
            "candidate_evaluations": consumed_budget,
            "attempts": attempts,
            "status": "completed" if consumed_budget == max_budget else "exhausted",
        },
    )


def _record_invalid_attempt(
    context: SearchContext,
    *,
    objective_id: str,
    run_id: str,
    condition: Mapping[str, Any],
    condition_id: str,
    replicate: int,
    iteration: int,
    candidate_seed: int,
    parent_strategy: str,
    error: str,
    consumed_budget: int,
    attempts: int,
    best: Mapping[str, Any] | None,
    consume_budget: bool,
) -> int:
    context.counts["invalid_candidates"] += 1
    if consume_budget:
        consumed_budget += 1
        context.counts["candidate_evaluations"] += 1
    context.trajectory.append(
        _event_for_error(
            protocol=context.protocol,
            objective_id=objective_id,
            run_id=run_id,
            condition=condition,
            iteration=iteration,
            budget=max(1, consumed_budget),
            seed=candidate_seed,
            parent_strategy=parent_strategy,
            error=error,
        )
    )
    if consumed_budget in context.protocol.budgets:
        _write_budget_row(
            context,
            objective_id=objective_id,
            run_id=run_id,
            condition_id=condition_id,
            replicate=replicate,
            budget=consumed_budget,
            attempts=attempts,
            best=best,
            status="invalid",
        )
    return consumed_budget


def _propose_candidate(
    *,
    operator: Any,
    context: SearchContext,
    objective_id: str,
    condition_id: str,
    replicate: int,
    iteration: int,
    feedback: Mapping[str, Any],
) -> tuple[CandidateProposal | None, Path | None, str | None]:
    try:
        proposal: CandidateProposal = operator.next_candidate(iteration=iteration - 1, feedback=feedback)
        module_name = _slug(
            f"eswa_{context.protocol.experiment_id}_{objective_id}_{condition_id}_{replicate}_{iteration}"
        )
        candidate_path = context.output / "candidates" / f"{module_name}_{proposal.spec.sha256[:8]}.py"
        compile_strategy(
            proposal.spec,
            candidate_path,
            name=module_name,
            grammar=context.grammar,
        )
    except Exception as exc:
        return None, None, str(exc)
    return proposal, candidate_path, None


def _evaluate_candidate(
    context: SearchContext,
    *,
    candidate_path: Path,
    candidate_output: Path,
    objective: ObjectiveSpec,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], str, float]:
    started = time.perf_counter()
    try:
        from tools.agent_strategy_backtest import run_agent_strategy_backtest

        backtest_window = context.protocol.payload["windows"]["is"]
        payload = run_agent_strategy_backtest(
            module_or_path=str(candidate_path),
            start_time=backtest_window["start"],
            end_time=backtest_window["end"],
            output_dir=candidate_output,
            panel_source="parquet",
            panel_path=str(
                resolve_protocol_file(context.protocol_file, context.protocol.payload["data"]["panel"]["path"])
            ),
            profile_timing=True,
            allow_outside_generated=True,
            extra_overrides=_engine_overrides(context.protocol),
            stock_code_list=context.codes,
        )
        metrics = _load_curve_metrics(candidate_output, payload)
        objective_result = evaluate_objectives([objective], metrics)
        candidate_status = "evaluated" if payload.get("ok") else "invalid"
    except Exception as exc:
        payload = {"ok": False, "status": "failed", "reason": str(exc), "metrics": {}}
        metrics = {"error": str(exc)}
        objective_result = {"passed": False, "unmet": [objective.objective_id], "objectives": []}
        candidate_status = "failed"
    return payload, metrics, objective_result, candidate_status, time.perf_counter() - started


def _candidate_event(
    context: SearchContext,
    *,
    objective_id: str,
    run_id: str,
    condition: Mapping[str, Any],
    condition_id: str,
    iteration: int,
    consumed_budget: int,
    proposal: CandidateProposal,
    metrics: Mapping[str, Any],
    objective_result: Mapping[str, Any],
    candidate_status: str,
    elapsed: float,
    candidate_seed: int,
) -> TrajectoryEvent:
    model, version, prompt = _operator_identity(context.protocol, condition)
    llm = context.protocol.payload["llm"]
    return TrajectoryEvent.from_mapping(
        {
            "experiment_id": context.protocol.experiment_id,
            "objective_id": objective_id,
            "run_id": run_id,
            "iteration": iteration,
            "condition": condition_id,
            "budget": consumed_budget,
            "strategy_version": proposal.spec.sha256,
            "parent_strategy": proposal.parent_strategy,
            "dataset_version": str(context.identity["dataset_id"]),
            "universe_version": str(context.identity["universe"]["sha256"]),
            "llm_model": model,
            "llm_version": version,
            "prompt_version": prompt,
            "metrics": dict(metrics),
            "constraint_status": "passed" if objective_result.get("passed") else "unmet" if candidate_status == "evaluated" else "invalid",
            "modification_type": proposal.modification_type,
            "execution_time_sec": elapsed,
            "token_cost": proposal.token_cost,
            "status": candidate_status,
            "seed": candidate_seed,
            "api_request_id": proposal.api_request_id,
            "strategy_hash": proposal.spec.sha256,
            "llm_api_date": str(llm.get("api_date") or ""),
            "sampling": {"temperature": llm.get("temperature"), "top_p": llm.get("top_p")},
        }
    )


def _run_replicate(
    context: SearchContext,
    *,
    objective: ObjectiveSpec,
    condition: Mapping[str, Any],
    replicate: int,
) -> None:
    objective_id = objective.objective_id
    condition_id = str(condition["id"])
    operator_name = str(condition["operator"])
    run_id = f"{context.protocol.experiment_id}-{_slug(objective_id)}-{_slug(condition_id)}-r{replicate:02d}"
    rng = random.Random(_seed(int(context.protocol.payload["seed"]), objective_id, condition_id, replicate))
    try:
        operator = build_operator(
            operator_name,
            rng,
            context.grammar,
            external_command=condition.get("command", context.external_command),
            condition_id=condition_id,
        )
    except OperatorError as exc:
        raise ProtocolError(f"{run_id}: {exc}") from exc
    best: dict[str, Any] | None = None
    feedback: dict[str, Any] = {}
    parent_strategy = "ROOT"
    first_success_budget: int | None = None
    consumed_budget = 0
    attempts = 0
    seen_candidates: set[str] = set()
    max_budget = max(context.protocol.budgets)
    max_attempts = max_budget * max(3, int(context.protocol.payload["accounting"].get("max_api_retries", 0)) + 2)
    while consumed_budget < max_budget and attempts < max_attempts:
        attempts += 1
        iteration = attempts
        candidate_seed = _seed(int(context.protocol.payload["seed"]), run_id, iteration)
        proposal, candidate_path, error = _propose_candidate(
            operator=operator,
            context=context,
            objective_id=objective_id,
            condition_id=condition_id,
            replicate=replicate,
            iteration=iteration,
            feedback=feedback,
        )
        if error is not None or proposal is None or candidate_path is None:
            consumed_budget = _record_invalid_attempt(
                context,
                objective_id=objective_id,
                run_id=run_id,
                condition=condition,
                condition_id=condition_id,
                replicate=replicate,
                iteration=iteration,
                candidate_seed=candidate_seed,
                parent_strategy=parent_strategy,
                error=error or "candidate proposal was empty",
                consumed_budget=consumed_budget,
                attempts=attempts,
                best=None,
                consume_budget=bool(context.protocol.payload["accounting"]["invalid_consumes_budget"]),
            )
            continue
        candidate_key = proposal.spec.sha256
        if candidate_key in seen_candidates:
            consumed_budget = _record_invalid_attempt(
                context,
                objective_id=objective_id,
                run_id=run_id,
                condition=condition,
                condition_id=condition_id,
                replicate=replicate,
                iteration=iteration,
                candidate_seed=candidate_seed,
                parent_strategy=proposal.parent_strategy,
                error="duplicate candidate DSL content",
                consumed_budget=consumed_budget,
                attempts=attempts,
                best=best,
                consume_budget=bool(context.protocol.payload["accounting"]["duplicate_consumes_budget"]),
            )
            continue
        seen_candidates.add(candidate_key)
        candidate_output = context.output / "runs" / _slug(run_id) / f"candidate_{attempts:03d}"
        payload, metrics, objective_result, candidate_status, elapsed = _evaluate_candidate(
            context,
            candidate_path=candidate_path,
            candidate_output=candidate_output,
            objective=objective,
        )
        consumed_budget += 1
        context.counts["candidate_evaluations"] += 1
        context.counts["completed_candidates"] += int(candidate_status == "evaluated")
        context.counts["invalid_candidates"] += int(candidate_status != "evaluated")
        evaluated = objective_result.get("objectives", [])
        gap = evaluated[0].get("gap") if evaluated else None
        source_sha256 = _sha256_file(candidate_path)
        if candidate_status == "evaluated" and gap is not None and (best is None or float(gap) < float(best["gap"])):
            best = {
                "gap": float(gap),
                "metrics": metrics,
                "candidate": proposal.spec.sha256,
                "source_sha256": source_sha256,
                "passed": bool(objective_result.get("passed")),
            }
        if first_success_budget is None and objective_result.get("passed") and candidate_status == "evaluated":
            first_success_budget = consumed_budget
        feedback = _feedback(objective_result, metrics)
        parent_strategy = proposal.spec.sha256
        context.trajectory.append(
            _candidate_event(
                context,
                objective_id=objective_id,
                run_id=run_id,
                condition=condition,
                condition_id=condition_id,
                iteration=iteration,
                consumed_budget=consumed_budget,
                proposal=proposal,
                metrics=metrics,
                objective_result=objective_result,
                candidate_status=candidate_status,
                elapsed=elapsed,
                candidate_seed=candidate_seed,
            )
        )
        if consumed_budget in context.protocol.budgets:
            _write_budget_row(
                context,
                objective_id=objective_id,
                run_id=run_id,
                condition_id=condition_id,
                replicate=replicate,
                budget=consumed_budget,
                attempts=attempts,
                best=best,
                status=candidate_status,
            )
    _write_run_summary(
        context,
        objective_id=objective_id,
        run_id=run_id,
        condition_id=condition_id,
        replicate=replicate,
        best=best,
        consumed_budget=consumed_budget,
        attempts=attempts,
        first_success_budget=first_success_budget,
    )


def run_search(context: SearchContext, objectives: Sequence[Mapping[str, Any]]) -> None:
    for objective_raw in sorted(objectives, key=lambda item: str(item.get("id") or "").casefold()):
        objective = ObjectiveSpec.from_mapping(objective_raw)
        for condition in context.protocol.payload["conditions"]:
            for replicate in range(1, context.protocol.replicates + 1):
                context.counts["runs"] += 1
                _run_replicate(
                    context,
                    objective=objective,
                    condition=condition,
                    replicate=replicate,
                )


__all__ = ["SearchContext", "run_search"]
