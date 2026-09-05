"""Fail-closed comparison for rewrite acceptance reports."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
import math
from statistics import median
from typing import Any


REPORT_SCHEMA_VERSION = 1
PERFORMANCE_FIELDS = (
    "backtest_wall_sec_samples",
    "wall_sec_samples",
    "peak_working_set_bytes_samples",
    "peak_uss_bytes_samples",
)


def _first_difference(
    left: object,
    right: object,
    path: tuple[object, ...] = (),
) -> dict[str, object] | None:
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
        return {
            str(owner): value
            for owner, value in raw.items()
            if isinstance(value, Mapping)
        }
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


def _required_section_difference(
    baseline: Mapping[str, Any],
    candidate: Mapping[str, Any],
    name: str,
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
) -> dict[str, Any]:
    performance_owner_names = {
        owner for owner, record in baseline.items() if isinstance(record.get("performance"), Mapping)
    } | {
        owner for owner, record in candidate.items() if isinstance(record.get("performance"), Mapping)
    }
    if not performance_owner_names:
        return {"ok": True, "status": "not_provided", "owners": {}, "findings": []}

    findings: list[dict[str, object]] = []
    owners: dict[str, Any] = {}
    for owner in sorted(performance_owner_names, key=str.casefold):
        base_record = baseline.get(owner)
        candidate_record = candidate.get(owner)
        if base_record is None:
            findings.append({"owner": owner, "code": "baseline_owner_missing"})
            continue
        if candidate_record is None:
            findings.append({"owner": owner, "code": "candidate_owner_missing"})
            continue
        owner_result: dict[str, Any] = {}
        for field in PERFORMANCE_FIELDS:
            base_values = _finite_samples(_performance_samples(base_record, field))
            candidate_values = _finite_samples(_performance_samples(candidate_record, field))
            if (
                base_values is None
                or candidate_values is None
                or len(base_values) != paired_runs
                or len(candidate_values) != paired_runs
            ):
                findings.append(
                    {
                        "owner": owner,
                        "field": field,
                        "code": "paired_samples_missing_or_wrong_count",
                        "expected": paired_runs,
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
                        "field": field,
                        "code": "candidate_performance_regression",
                        "baseline_median": baseline_median,
                        "candidate_median": candidate_median,
                        "first_positive_pair": next(
                            (index for index, delta in enumerate(deltas) if delta > 0),
                            None,
                        ),
                    }
                )
        owners[owner] = owner_result
    return {"ok": not findings, "status": "compared", "owners": owners, "findings": findings}


def compare_reports(
    baseline: Mapping[str, Any],
    candidate: Mapping[str, Any],
    *,
    paired_runs: int,
    require_all_owners: bool,
) -> dict[str, Any]:
    if int(paired_runs) < 1:
        raise ValueError("paired_runs must be >= 1")
    baseline_owners = _owner_records(baseline)
    candidate_owners = _owner_records(candidate)
    identity_difference = _required_section_difference(baseline, candidate, "identity")
    workload_difference = _required_section_difference(baseline, candidate, "workload")
    owner_difference = None
    if (
        require_all_owners
        or set(baseline_owners) != set(candidate_owners)
        or not baseline_owners
        or not candidate_owners
    ):
        owner_difference = _first_difference(
            sorted(baseline_owners, key=str.casefold),
            sorted(candidate_owners, key=str.casefold),
        )
        if owner_difference is None and (not baseline_owners or not candidate_owners):
            owner_difference = {
                "path": ["owners"],
                "baseline": sorted(baseline_owners, key=str.casefold),
                "candidate": sorted(candidate_owners, key=str.casefold),
            }

    digest_findings: list[dict[str, object]] = []
    compared_owners = sorted(set(baseline_owners) | set(candidate_owners), key=str.casefold)
    for owner in compared_owners:
        base_record = baseline_owners.get(owner)
        candidate_record = candidate_owners.get(owner)
        if base_record is None or candidate_record is None:
            continue
        base_digest = str(base_record.get("financial_digest") or "").strip()
        candidate_digest = str(candidate_record.get("financial_digest") or "").strip()
        if not base_digest or not candidate_digest:
            digest_findings.append(
                {
                    "owner": owner,
                    "code": "financial_digest_missing",
                    "baseline": base_digest,
                    "candidate": candidate_digest,
                }
            )
        elif (
            base_record.get("digest_stable") is not True
            or candidate_record.get("digest_stable") is not True
        ):
            digest_findings.append(
                {
                    "owner": owner,
                    "code": "financial_digest_unstable",
                    "baseline_stable": base_record.get("digest_stable"),
                    "candidate_stable": candidate_record.get("digest_stable"),
                    "baseline_samples": base_record.get("financial_digest_samples"),
                    "candidate_samples": candidate_record.get("financial_digest_samples"),
                }
            )
        elif base_digest != candidate_digest:
            finding: dict[str, object] = {
                "owner": owner,
                "code": "financial_digest_mismatch",
                "field": "financial_digest",
                "position": 0,
                "baseline": base_digest,
                "candidate": candidate_digest,
            }
            base_payload = base_record.get("financial_payload")
            candidate_payload = candidate_record.get("financial_payload")
            if base_payload is not None and candidate_payload is not None:
                difference = _first_difference(base_payload, candidate_payload, ("financial_payload",))
                if difference is not None:
                    finding["difference"] = difference
                    finding["field"] = ".".join(str(item) for item in difference.get("path", ()))
                    finding["position"] = next(
                        (item for item in difference.get("path", ()) if isinstance(item, int)),
                        0,
                    )
            digest_findings.append(finding)

    performance = _compare_performance(
        baseline_owners,
        candidate_owners,
        paired_runs=int(paired_runs),
    )
    hard_failures: list[dict[str, object]] = []
    for code, difference in (
        ("identity_mismatch", identity_difference),
        ("workload_mismatch", workload_difference),
        ("owner_set_mismatch", owner_difference),
    ):
        if difference is not None:
            hard_failures.append({"code": code, "difference": difference})
    hard_failures.extend(digest_findings)
    hard_failures.extend(performance["findings"])
    has_incomplete_performance = any(
        finding.get("code") == "paired_samples_missing_or_wrong_count"
        for finding in performance["findings"]
    )
    hard_failure_codes = {
        "identity_mismatch",
        "workload_mismatch",
        "owner_set_mismatch",
        "financial_digest_mismatch",
        "financial_digest_unstable",
        "candidate_performance_regression",
        "candidate_owner_missing",
        "baseline_owner_missing",
    }
    if hard_failures and any(finding.get("code") in hard_failure_codes for finding in hard_failures):
        status = "FAIL"
    elif has_incomplete_performance or any(
        finding.get("code") == "financial_digest_missing" for finding in digest_findings
    ):
        status = "INCONCLUSIVE"
    else:
        status = "PASS"
    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "status": status,
        "ok": status == "PASS",
        "paired_runs": int(paired_runs),
        "identity_match": identity_difference is None,
        "workload_match": workload_difference is None,
        "owner_set_match": owner_difference is None,
        "financial_exact": not digest_findings,
        "performance": performance,
        "findings": hard_failures,
    }


__all__ = ["REPORT_SCHEMA_VERSION", "compare_reports"]
