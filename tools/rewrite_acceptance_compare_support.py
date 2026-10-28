"""Shared report parsing and performance comparison helpers."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from statistics import median
from typing import Any

PERFORMANCE_FIELDS = (
    "backtest_wall_sec_samples",
    "wall_sec_samples",
    "peak_working_set_bytes_samples",
    "peak_uss_bytes_samples",
)


def _report_identity_section(report: Mapping[str, Any]) -> tuple[str, object]:
    """Select the side independent identity used by old and Web reports."""

    if isinstance(report.get("comparison_identity"), Mapping):
        return "comparison_identity", report["comparison_identity"]
    return "identity", report.get("identity")


def _owner_cases(record: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    cases = record.get("cases")
    if isinstance(cases, Mapping):
        return {str(case): value for case, value in cases.items() if isinstance(value, Mapping)}
    return {"default": record}


def _case_status(record: Mapping[str, Any]) -> str:
    return str(record.get("status") or "").strip().casefold()


def _case_financial_payload(record: Mapping[str, Any]) -> object:
    payload = record.get("financial_payload")
    if payload is not None:
        return payload
    payload_path = record.get("financial_payload_path")
    if not payload_path:
        return None
    try:
        import json
        from pathlib import Path

        return json.loads(Path(str(payload_path)).read_text(encoding="utf-8"))
    except (OSError, TypeError, ValueError):
        return None


def _dataframe_difference_context(payload: object, path: Sequence[object]) -> dict[str, object] | None:
    """Add date/stock/field context for canonical dataframe row differences."""

    current = payload
    for index, item in enumerate(path):
        if isinstance(current, Mapping) and current.get("__dataframe__") is True:
            tail = path[index:]
            if len(tail) >= 2 and tail[0] == "rows" and isinstance(tail[1], int):
                row_index = int(tail[1])
                rows = current.get("rows")
                columns = current.get("columns")
                if isinstance(rows, Sequence) and row_index < len(rows):
                    row = rows[row_index]
                    if isinstance(row, Mapping):
                        field = str(tail[2]) if len(tail) > 2 else ""
                        context: dict[str, object] = {"row_index": row_index, "field": field}
                        for key in ("trade_date", "stock_code", "date", "symbol"):
                            if key in row:
                                context[key] = row[key]
                        if isinstance(columns, Sequence):
                            context["columns"] = [str(column) for column in columns]
                        return context
        if isinstance(current, Mapping):
            if item in current:
                current = current[item]
            else:
                return None
        elif isinstance(current, Sequence) and not isinstance(current, (str, bytes)) and isinstance(item, int):
            if item >= len(current):
                return None
            current = current[item]
        else:
            return None
    return None


def _decorate_difference(
    difference: dict[str, object], baseline_payload: object, candidate_payload: object
) -> dict[str, object]:
    path = difference.get("path")
    if not isinstance(path, Sequence):
        return difference
    payload_path = tuple(path)
    if payload_path and payload_path[0] == "financial_payload":
        payload_path = payload_path[1:]
    base_context = _dataframe_difference_context(baseline_payload, payload_path)
    candidate_context = _dataframe_difference_context(candidate_payload, payload_path)
    context = base_context or candidate_context
    if context is not None:
        difference = dict(difference)
        difference["location"] = context
    return difference


def _first_difference(left: object, right: object, path: tuple[object, ...] = ()) -> dict[str, object] | None:
    if isinstance(left, Mapping) and isinstance(right, Mapping):
        keys = sorted(set(left) | set(right), key=lambda value: str(value).casefold())
        for key in keys:
            if key not in left or key not in right:
                return {"path": [*path, key], "baseline": left.get(key), "candidate": right.get(key)}
            difference = _first_difference(left[key], right[key], (*path, key))
            if difference is not None:
                return difference
        return None
    if (
        isinstance(left, Sequence)
        and not isinstance(left, (str, bytes))
        and isinstance(right, Sequence)
        and not isinstance(right, (str, bytes))
    ):
        if len(left) != len(right):
            return {"path": [*path, "length"], "baseline": len(left), "candidate": len(right)}
        for index, (left_item, right_item) in enumerate(zip(left, right)):
            difference = _first_difference(left_item, right_item, (*path, index))
            if difference is not None:
                return difference
        return None
    if left != right:
        return {"path": list(path), "baseline": left, "candidate": right}
    return None


def _owner_records(report: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    raw = report.get("owners")
    if raw is None:
        raw = report.get("owner_results")
    if isinstance(raw, Mapping):
        return {str(owner): value for owner, value in raw.items() if isinstance(value, Mapping)}
    if isinstance(raw, list):
        records: dict[str, Mapping[str, Any]] = {}
        for item in raw:
            if not isinstance(item, Mapping):
                continue
            owner = str(item.get("owner") or item.get("module") or "").strip()
            if owner:
                records[owner] = item
        return records
    return {}


def _finite_samples(value: object) -> list[float] | None:
    if not isinstance(value, list) or not value:
        return None
    samples: list[float] = []
    for item in value:
        if isinstance(item, bool):
            return None
        try:
            number = float(item)
        except (TypeError, ValueError, OverflowError):
            return None
        if not math.isfinite(number) or number < 0:
            return None
        samples.append(number)
    return samples


def _performance_samples(record: Mapping[str, Any], field: str) -> object:
    performance = record.get("performance")
    if isinstance(performance, Mapping) and field in performance:
        return performance[field]
    return record.get(field)


def _stage_comparison(baseline: Mapping[str, Any], candidate: Mapping[str, Any], *, paired_runs: int) -> dict[str, Any]:
    field = "stage_timings_sec_samples"
    left = _performance_samples(baseline, field)
    right = _performance_samples(candidate, field)
    order_problem = _paired_order_problem(baseline, candidate, paired_runs=paired_runs)
    if order_problem:
        return {"status": "incomplete", "stages": {}, "findings": [order_problem]}
    if left is None and right is None:
        return {"status": "not_provided", "stages": {}, "findings": []}
    if not isinstance(left, Mapping) or not isinstance(right, Mapping) or not left or not right:
        return {"status": "incomplete", "stages": {}, "findings": [{"code": "stage_timings_missing"}]}
    findings = []
    stages = {}
    for name in sorted(set(left) | set(right), key=lambda value: str(value).casefold()):
        base_values = _finite_samples(left.get(name))
        candidate_values = _finite_samples(right.get(name))
        if (
            not isinstance(name, str)
            or not name.strip()
            or (
                base_values is None
                or candidate_values is None
                or len(base_values) != paired_runs
                or len(candidate_values) != paired_runs
            )
        ):
            findings.append({"stage": str(name), "code": "stage_samples_missing_or_invalid"})
            continue
        baseline_median = float(median(base_values))
        candidate_median = float(median(candidate_values))
        deltas = [right_value - left_value for left_value, right_value in zip(base_values, candidate_values)]
        stages[name] = {
            "baseline_median_sec": baseline_median,
            "candidate_median_sec": candidate_median,
            "median_delta_sec": candidate_median - baseline_median,
            "paired_deltas_sec": deltas,
            "paired_median_delta_sec": float(median(deltas)),
            "ratio": candidate_median / baseline_median if baseline_median else None,
            "regressed": candidate_median > baseline_median,
        }
    return {"status": "incomplete" if findings else "compared", "stages": stages, "findings": findings}


def _paired_order_problem(
    baseline: Mapping[str, Any], candidate: Mapping[str, Any], *, paired_runs: int
) -> dict[str, str] | None:
    left = _performance_samples(baseline, "sample_order")
    right = _performance_samples(candidate, "sample_order")
    if left is None and right is None:
        return None
    orders = []
    for side, values in (("baseline", left), ("candidate", right)):
        if not isinstance(values, list) or len(values) != paired_runs:
            return {"code": "paired_sample_order_invalid"}
        indices = []
        for value in values:
            if not isinstance(value, Mapping) or value.get("side") != side or type(value.get("pair_index")) is not int:
                return {"code": "paired_sample_order_invalid"}
            indices.append(value["pair_index"])
        if sorted(indices) != list(range(paired_runs)):
            return {"code": "paired_sample_order_invalid"}
        orders.append(indices)
    return None if orders[0] == orders[1] else {"code": "paired_sample_order_invalid"}


def _architecture_decision(status: str, performance: Mapping[str, Any]) -> dict[str, Any]:
    analysis = performance.get("stage_analysis", {})
    evidence_status = analysis.get("status", "not_provided")
    if status == "FAIL":
        decision, reason = "BLOCK", "financial_or_overall_performance_gate_failed"
    elif status != "PASS" or performance.get("status") != "compared" or evidence_status != "compared":
        decision, reason = "DEFER", "acceptance_or_stage_evidence_incomplete"
    else:
        decision, reason = "ACCEPT", "financial_exact_and_overall_performance_passed"
    return {
        "status": decision,
        "reason": reason,
        "stage_evidence_status": evidence_status,
        "investigation_priorities": analysis.get("regressions", []),
        "stage_timings_additive": False,
    }


def _performance_case_records(owners: Mapping[str, Mapping[str, Any]]) -> dict[tuple[str, str], Mapping[str, Any]]:
    records: dict[tuple[str, str], Mapping[str, Any]] = {}
    for owner, record in owners.items():
        for case, case_record in _owner_cases(record).items():
            # A deferred/fatal sample only has orchestration timing (for
            # example, the preflight time before a resource deferral).  It is
            # not an execution measurement and must never be compared as a
            # candidate regression.  Legacy reports without a case status
            # remain eligible so the original acceptance schema keeps working.
            status = _case_status(case_record)
            if status in {"deferred_resource", "not_configured", "failed", "error", "timeout", "cancelled", "canceled"}:
                continue
            if isinstance(case_record.get("performance"), Mapping):
                records[(owner, case)] = case_record
    return records


def _required_section_difference(
    baseline: Mapping[str, Any], candidate: Mapping[str, Any], name: str
) -> dict[str, object] | None:
    left = baseline.get(name)
    right = candidate.get(name)
    if not isinstance(left, Mapping) or not isinstance(right, Mapping):
        return {"path": [name], "baseline": left, "candidate": right}
    return _first_difference(left, right, (name,))


def _compare_performance(
    baseline: Mapping[str, Mapping[str, Any]],
    candidate: Mapping[str, Mapping[str, Any]],
    *,
    paired_runs: int,
    paired_runs_by_case: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    baseline_performance = _performance_case_records(baseline)
    candidate_performance = _performance_case_records(candidate)
    performance_names = set(baseline_performance) | set(candidate_performance)
    if not performance_names:
        return {"ok": True, "status": "not_provided", "owners": {}, "findings": []}

    findings: list[dict[str, object]] = []
    owners: dict[str, Any] = {}
    stage_cases: list[dict[str, Any]] = []
    stage_regressions: list[dict[str, Any]] = []
    for owner, case in sorted(performance_names, key=lambda item: (item[0].casefold(), item[1].casefold())):
        case_runs = (paired_runs_by_case or {}).get(owner, {}).get(case, paired_runs)
        if type(case_runs) is not int or case_runs < paired_runs:
            raise ValueError("per-case paired runs cannot reduce the required sample count")
        original_cases = [_owner_cases(records.get(owner, {})).get(case, {}) for records in (baseline, candidate)]
        if any(_case_status(record) in {"deferred_resource", "not_configured"} for record in original_cases):
            stage_cases.append({"owner": owner, "case": case, "status": "incomplete", "stages": {}, "findings": []})
            continue
        base_record = baseline_performance.get((owner, case))
        candidate_record = candidate_performance.get((owner, case))
        if base_record is None:
            findings.append({"owner": owner, "case": case, "code": "baseline_owner_missing"})
            continue
        if candidate_record is None:
            findings.append({"owner": owner, "case": case, "code": "candidate_owner_missing"})
            continue
        analysis = _stage_comparison(base_record, candidate_record, paired_runs=case_runs)
        stage_cases.append({"owner": owner, "case": case, **analysis})
        stage_regressions.extend(
            {"owner": owner, "case": case, "stage": name, **values}
            for name, values in analysis["stages"].items()
            if values["regressed"]
        )
        order_problem = _paired_order_problem(base_record, candidate_record, paired_runs=case_runs)
        if order_problem:
            findings.append({"owner": owner, "case": case, **order_problem})
            continue
        owner_result: dict[str, Any] = {}
        for field in PERFORMANCE_FIELDS:
            base_values = _finite_samples(_performance_samples(base_record, field))
            candidate_values = _finite_samples(_performance_samples(candidate_record, field))
            # These are measured process times/footprints, never counters.
            # Zero means an unavailable probe, not a free or instantaneous run.
            if base_values is not None and any(value <= 0 for value in base_values):
                base_values = None
            if candidate_values is not None and any(value <= 0 for value in candidate_values):
                candidate_values = None
            if (
                base_values is None
                or candidate_values is None
                or len(base_values) != case_runs
                or len(candidate_values) != case_runs
            ):
                findings.append(
                    {
                        "owner": owner,
                        "case": case,
                        "field": field,
                        "code": "paired_samples_missing_or_wrong_count",
                        "expected": case_runs,
                        "baseline_count": 0 if base_values is None else len(base_values),
                        "candidate_count": 0 if candidate_values is None else len(candidate_values),
                    }
                )
                continue
            baseline_median = float(median(base_values))
            candidate_median = float(median(candidate_values))
            deltas = [
                float(candidate_value - baseline_value)
                for baseline_value, candidate_value in zip(base_values, candidate_values)
            ]
            owner_result[field] = {
                "baseline_median": baseline_median,
                "candidate_median": candidate_median,
                "median_delta": candidate_median - baseline_median,
                "paired_deltas": deltas,
                "ok": candidate_median <= baseline_median,
            }
            if candidate_median > baseline_median:
                findings.append(
                    {
                        "owner": owner,
                        "case": case,
                        "field": field,
                        "code": "candidate_performance_regression",
                        "baseline_median": baseline_median,
                        "candidate_median": candidate_median,
                        "first_positive_pair": next((index for index, delta in enumerate(deltas) if delta > 0), None),
                    }
                )
        if case == "default":
            owners[owner] = owner_result
        else:
            owners.setdefault(owner, {}).setdefault("cases", {})[case] = owner_result
    all_cases = {
        (owner, case)
        for records in (baseline, candidate)
        for owner, record in records.items()
        for case in _owner_cases(record)
    }
    stage_cases.extend(
        {"owner": owner, "case": case, "status": "not_provided", "stages": {}, "findings": []}
        for owner, case in sorted(all_cases - performance_names)
    )
    stage_status = (
        "compared" if stage_cases and all(item["status"] == "compared" for item in stage_cases) else "incomplete"
    )
    if stage_cases and all(item["status"] == "not_provided" for item in stage_cases):
        stage_status = "not_provided"
    return {
        "ok": not findings,
        "status": "compared",
        "owners": owners,
        "findings": findings,
        "stage_analysis": {
            "status": stage_status,
            "cases": stage_cases,
            "regressions": sorted(
                stage_regressions,
                key=lambda item: (
                    -item["median_delta_sec"],
                    item["owner"].casefold(),
                    item["case"].casefold(),
                    item["stage"].casefold(),
                ),
            ),
        },
    }
