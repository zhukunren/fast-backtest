"""Result extraction from the append-only ESWA experiment artifacts."""
from __future__ import annotations

import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import median
from typing import Any, Mapping, Sequence

from .protocol import ProtocolError, stable_hash
from .statistics import (
    benjamini_hochberg_adjust,
    bonferroni_adjust,
    holm_adjust,
    paired_gap_bootstrap,
    summarize_paired_budget_rows,
)


def _read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ProtocolError(f"invalid JSON artifact: {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise ProtocolError(f"JSON artifact must be an object: {path}")
    return payload


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise ProtocolError(f"JSONL artifact does not exist: {path}")
    rows: list[dict[str, Any]] = []
    for line_number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        try:
            value = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ProtocolError(f"invalid JSONL at {path}:{line_number}: {exc}") from exc
        if not isinstance(value, dict):
            raise ProtocolError(f"JSONL row must be an object at {path}:{line_number}")
        rows.append(value)
    if not rows:
        raise ProtocolError(f"JSONL artifact is empty: {path}")
    return rows


def _bool(value: Any) -> bool:
    if not isinstance(value, bool):
        raise ProtocolError("budget result success must be boolean")
    return value


def _summary(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, int], list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        condition = str(row.get("condition") or "").strip()
        try:
            budget = int(row.get("budget"))
        except (TypeError, ValueError) as exc:
            raise ProtocolError("budget result budget must be an integer") from exc
        if not condition or budget <= 0:
            raise ProtocolError("budget result condition/budget are invalid")
        grouped[(condition, budget)].append(row)
    output: list[dict[str, Any]] = []
    for (condition, budget), items in sorted(grouped.items(), key=lambda item: (item[0][1], item[0][0].casefold())):
        successes = [_bool(item.get("success")) for item in items]
        gaps, attempts = _summary_values(items)
        output.append(
            {
                "condition": condition,
                "budget": budget,
                "n": len(items),
                "successes": sum(successes),
                "success_rate": sum(successes) / len(successes),
                "best_gap_n": len(gaps),
                "best_gap_mean": sum(gaps) / len(gaps) if gaps else None,
                "best_gap_median": median(gaps) if gaps else None,
                "attempts_mean": sum(attempts) / len(attempts) if attempts else None,
            }
        )
    return output


def _summary_values(items: Sequence[Mapping[str, Any]]) -> tuple[list[float], list[int]]:
    gaps: list[float] = []
    attempts: list[int] = []
    for item in items:
        if item.get("best_gap") is not None:
            try:
                gap = float(item["best_gap"])
            except (TypeError, ValueError) as exc:
                raise ProtocolError("budget result best_gap must be numeric or null") from exc
            if math.isfinite(gap):
                gaps.append(gap)
        if item.get("attempts") is not None:
            attempts.append(int(item["attempts"]))
    return gaps, attempts


def _load_and_validate_artifacts(
    root: Path,
) -> tuple[Mapping[str, Any], str, list[dict[str, Any]], list[dict[str, Any]]]:
    protocol_artifact = _read_json(root / "resolved_protocol.json")
    protocol = protocol_artifact.get("protocol")
    if not isinstance(protocol, Mapping):
        raise ProtocolError("resolved_protocol.json is missing protocol")
    protocol_sha256 = str(protocol_artifact.get("protocol_sha256") or "").strip()
    if len(protocol_sha256) != 64:
        raise ProtocolError("resolved_protocol.json is missing protocol_sha256")
    if stable_hash(protocol) != protocol_sha256:
        raise ProtocolError("resolved_protocol.json protocol hash does not match its payload")
    budget_rows = _read_jsonl(root / "budget_results.jsonl")
    run_rows = _read_jsonl(root / "run_summaries.jsonl")
    _validate_result_rows(protocol, protocol_sha256, budget_rows, run_rows)
    return protocol, protocol_sha256, budget_rows, run_rows


def _validate_result_rows(
    protocol: Mapping[str, Any],
    protocol_sha256: str,
    budget_rows: Sequence[Mapping[str, Any]],
    run_rows: Sequence[Mapping[str, Any]],
) -> None:
    expected_run_count = len(protocol["objectives"]) * len(protocol["conditions"]) * int(protocol["replicates"])
    if len(run_rows) != expected_run_count:
        raise ProtocolError(f"run summary count mismatch: expected={expected_run_count} actual={len(run_rows)}")
    expected_budget_rows = expected_run_count * len(protocol["budgets"])
    if len(budget_rows) != expected_budget_rows:
        raise ProtocolError(f"budget row count mismatch: expected={expected_budget_rows} actual={len(budget_rows)}")
    for row in [*budget_rows, *run_rows]:
        if str(row.get("protocol_sha256") or "").strip() != protocol_sha256:
            raise ProtocolError("experiment result row protocol hash does not match resolved protocol")
    expected_budgets = {int(item) for item in protocol["budgets"]}
    groups: dict[tuple[str, str, str], set[int]] = defaultdict(set)
    for row in budget_rows:
        key = (str(row.get("objective_id") or ""), str(row.get("condition") or ""), str(row.get("replicate") or ""))
        budget = int(row.get("budget"))
        if budget in groups[key]:
            raise ProtocolError(f"duplicate budget row: {key} budget={budget}")
        groups[key].add(budget)
    if any(budgets != expected_budgets for budgets in groups.values()) or len(groups) != expected_run_count:
        raise ProtocolError("budget rows do not form one complete curve per run")


def _build_comparisons(
    protocol: Mapping[str, Any],
    budget_rows: Sequence[Mapping[str, Any]],
    primary_budget: int,
) -> tuple[list[dict[str, Any]], dict[str, float]]:
    conditions = [str(item["id"]) for item in protocol["conditions"]]
    comparisons: list[dict[str, Any]] = []
    p_values: dict[str, float] = {}
    for left, right in (("one_shot", "iterative"), ("random", "iterative")):
        if left not in conditions or right not in conditions:
            continue
        key = f"{right}_vs_{left}_success_b{primary_budget}"
        comparison = summarize_paired_budget_rows(
            budget_rows,
            left_condition=left,
            right_condition=right,
            budget=primary_budget,
        )
        comparison["comparison_id"] = key
        comparisons.append(comparison)
        p_values[key] = float(comparison["mcnemar"]["p_value"])
        comparison["paired_gap_bootstrap"] = _try_paired_gap_bootstrap(
            budget_rows,
            left_condition=left,
            right_condition=right,
            budget=primary_budget,
            seed=int(protocol["seed"]),
            repetitions=max(100, int(protocol["statistics"]["bootstrap_reps"])),
        )
    return comparisons, p_values


def _try_paired_gap_bootstrap(
    rows: Sequence[Mapping[str, Any]],
    *,
    left_condition: str,
    right_condition: str,
    budget: int,
    seed: int,
    repetitions: int,
) -> dict[str, Any]:
    try:
        return paired_gap_bootstrap(
            rows,
            left_condition=left_condition,
            right_condition=right_condition,
            budget=budget,
            seed=seed,
            repetitions=repetitions,
        )
    except Exception as exc:
        return {"status": "not_available", "reason": str(exc)}


def _adjust_p_values(method: str, p_values: Mapping[str, float]) -> dict[str, float]:
    if method == "holm" and p_values:
        return holm_adjust(p_values)
    if method == "bonferroni" and p_values:
        return bonferroni_adjust(p_values)
    if method == "fdr_bh" and p_values:
        return benjamini_hochberg_adjust(p_values)
    return dict(p_values)


def extract_results(output_dir: str | Path) -> dict[str, Any]:
    root = Path(output_dir).expanduser().resolve()
    protocol, protocol_sha256, budget_rows, run_rows = _load_and_validate_artifacts(root)
    summaries = _summary(budget_rows)
    primary_budget = int(protocol["statistics"]["primary_budget"])
    comparisons, p_values = _build_comparisons(protocol, budget_rows, primary_budget)
    comparison_method = str(protocol["statistics"]["multiple_comparison"]).casefold()
    result = {
        "schema_version": 1,
        "status": "extracted",
        "protocol_sha256": protocol_sha256,
        "experiment_id": protocol.get("experiment_id"),
        "primary_budget": primary_budget,
        "budget_summary": summaries,
        "paired_comparisons": comparisons,
        "adjusted_p_values": _adjust_p_values(comparison_method, p_values),
        "multiple_comparison": comparison_method,
        "run_count": len(run_rows),
        "budget_row_count": len(budget_rows),
    }
    result["result_sha256"] = stable_hash(result)
    return result


__all__ = ["extract_results"]
