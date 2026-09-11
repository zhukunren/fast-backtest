"""Fail-closed comparison for rewrite acceptance reports."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from .rewrite_acceptance_compare_support import _case_financial_payload
from .rewrite_acceptance_compare_support import _case_status
from .rewrite_acceptance_compare_support import _compare_performance
from .rewrite_acceptance_compare_support import _decorate_difference
from .rewrite_acceptance_compare_support import _first_difference
from .rewrite_acceptance_compare_support import _owner_cases
from .rewrite_acceptance_compare_support import _owner_records
from .rewrite_acceptance_compare_support import _report_identity_section
from .rewrite_acceptance_compare_support import _required_section_difference


REPORT_SCHEMA_VERSION = 1
WEB_REPORT_KIND = "web27_rewrite_acceptance"
WEB_REPORT_SCHEMA_VERSION = 1

_FATAL_STATUSES = frozenset({"failed", "error", "timeout", "cancelled", "canceled"})
_INCOMPLETE_STATUSES = frozenset({"deferred_resource", "not_configured"})


def _expected_owner_difference(
    expected_owners: Sequence[str] | None,
    baseline_owners: Mapping[str, Mapping[str, Any]],
    candidate_owners: Mapping[str, Mapping[str, Any]],
) -> dict[str, object] | None:
    if expected_owners is None:
        return None
    expected = sorted(
        {str(owner).strip() for owner in expected_owners if str(owner).strip()},
        key=str.casefold,
    )
    for label, actual in (("baseline", baseline_owners), ("candidate", candidate_owners)):
        actual_names = sorted(actual, key=str.casefold)
        if actual_names != expected:
            return {
                "path": ["owners", label],
                "expected": expected,
                "actual": actual_names,
            }
    return None


def _owner_set_difference(
    baseline_owners: Mapping[str, Mapping[str, Any]],
    candidate_owners: Mapping[str, Mapping[str, Any]],
    *,
    require_all_owners: bool,
) -> dict[str, object] | None:
    if not (
        require_all_owners
        or set(baseline_owners) != set(candidate_owners)
        or not baseline_owners
        or not candidate_owners
    ):
        return None
    difference = _first_difference(
        sorted(baseline_owners, key=str.casefold),
        sorted(candidate_owners, key=str.casefold),
    )
    if difference is None and (not baseline_owners or not candidate_owners):
        return {
            "path": ["owners"],
            "baseline": sorted(baseline_owners, key=str.casefold),
            "candidate": sorted(candidate_owners, key=str.casefold),
        }
    return difference


def _case_status_findings(
    owner: str,
    case: str,
    baseline_case: Mapping[str, Any],
    candidate_case: Mapping[str, Any],
) -> list[dict[str, object]]:
    findings: list[dict[str, object]] = []
    for side, case_record in (("baseline", baseline_case), ("candidate", candidate_case)):
        status = _case_status(case_record)
        if status in _FATAL_STATUSES:
            findings.append(
                {
                    "owner": owner,
                    "case": case,
                    "code": "owner_execution_failed",
                    "side": side,
                    "status": status,
                    "error": case_record.get("error"),
                }
            )
        elif status in _INCOMPLETE_STATUSES:
            findings.append(
                {
                    "owner": owner,
                    "case": case,
                    "code": "acceptance_incomplete",
                    "side": side,
                    "status": status,
                    "error": case_record.get("error"),
                }
            )
    return findings


def _digest_mismatch_finding(
    owner: str,
    case: str,
    baseline_case: Mapping[str, Any],
    candidate_case: Mapping[str, Any],
) -> list[dict[str, object]]:
    baseline_digest = str(baseline_case.get("financial_digest") or "").strip()
    candidate_digest = str(candidate_case.get("financial_digest") or "").strip()
    if not baseline_digest or not candidate_digest:
        return [
            {
                "owner": owner,
                "case": case,
                "code": "financial_digest_missing",
                "baseline": baseline_digest,
                "candidate": candidate_digest,
            }
        ]
    if (
        baseline_case.get("digest_stable") is not True
        or candidate_case.get("digest_stable") is not True
    ):
        return [
            {
                "owner": owner,
                "case": case,
                "code": "financial_digest_unstable",
                "baseline_stable": baseline_case.get("digest_stable"),
                "candidate_stable": candidate_case.get("digest_stable"),
                "baseline_samples": baseline_case.get("financial_digest_samples"),
                "candidate_samples": candidate_case.get("financial_digest_samples"),
            }
        ]
    if baseline_digest == candidate_digest:
        return []

    finding: dict[str, object] = {
        "owner": owner,
        "case": case,
        "code": "financial_digest_mismatch",
        "field": "financial_digest",
        "position": 0,
        "baseline": baseline_digest,
        "candidate": candidate_digest,
    }
    baseline_payload = _case_financial_payload(baseline_case)
    candidate_payload = _case_financial_payload(candidate_case)
    if baseline_payload is not None and candidate_payload is not None:
        difference = _first_difference(
            baseline_payload,
            candidate_payload,
            ("financial_payload",),
        )
        if difference is not None:
            difference = _decorate_difference(
                difference,
                baseline_payload,
                candidate_payload,
            )
            finding["difference"] = difference
            path = difference.get("path", ())
            finding["field"] = ".".join(str(item) for item in path)
            finding["position"] = next(
                (item for item in path if isinstance(item, int)),
                0,
            )
    return [finding]


def _case_financial_findings(
    owner: str,
    case: str,
    baseline_case: Mapping[str, Any] | None,
    candidate_case: Mapping[str, Any] | None,
) -> list[dict[str, object]]:
    if baseline_case is None or candidate_case is None:
        return [
            {
                "owner": owner,
                "case": case,
                "code": "case_missing",
                "baseline": baseline_case is not None,
                "candidate": candidate_case is not None,
            }
        ]
    return _case_status_findings(owner, case, baseline_case, candidate_case) + _digest_mismatch_finding(
        owner,
        case,
        baseline_case,
        candidate_case,
    )


def _collect_digest_findings(
    baseline_owners: Mapping[str, Mapping[str, Any]],
    candidate_owners: Mapping[str, Mapping[str, Any]],
) -> list[dict[str, object]]:
    findings: list[dict[str, object]] = []
    owners = sorted(
        set(baseline_owners) | set(candidate_owners),
        key=str.casefold,
    )
    for owner in owners:
        baseline_record = baseline_owners.get(owner)
        candidate_record = candidate_owners.get(owner)
        if baseline_record is None or candidate_record is None:
            continue
        baseline_cases = _owner_cases(baseline_record)
        candidate_cases = _owner_cases(candidate_record)
        for case in sorted(
            set(baseline_cases) | set(candidate_cases),
            key=str.casefold,
        ):
            findings.extend(
                _case_financial_findings(
                    owner,
                    case,
                    baseline_cases.get(case),
                    candidate_cases.get(case),
                )
            )
    return findings


def _report_status_findings(
    baseline: Mapping[str, Any],
    candidate: Mapping[str, Any],
) -> list[dict[str, object]]:
    findings: list[dict[str, object]] = []
    for label, report in (("baseline", baseline), ("candidate", candidate)):
        status = str(report.get("status") or "").strip().casefold()
        if status in {"failed", "error"}:
            findings.append({"code": "report_failed", "side": label, "status": status})
        elif status in {"inconclusive", "deferred_resource"}:
            findings.append({"code": "report_incomplete", "side": label, "status": status})
    return findings


def _acceptance_status(
    hard_failures: Sequence[Mapping[str, Any]],
    performance: Mapping[str, Any],
) -> str:
    has_incomplete_performance = any(
        finding.get("code") == "paired_samples_missing_or_wrong_count"
        for finding in performance.get("findings", ())
        if isinstance(finding, Mapping)
    )
    incomplete_codes = {
        "acceptance_incomplete",
        "financial_digest_missing",
        "case_missing",
        "report_incomplete",
    }
    has_incomplete_acceptance = any(
        finding.get("code") in incomplete_codes
        for finding in hard_failures
    )
    hard_failure_codes = {
        "identity_mismatch",
        "workload_mismatch",
        "owner_set_mismatch",
        "expected_owner_set_mismatch",
        "report_failed",
        "financial_digest_mismatch",
        "financial_digest_unstable",
        "owner_execution_failed",
        "candidate_performance_regression",
        "candidate_owner_missing",
        "baseline_owner_missing",
    }
    if hard_failures and any(
        finding.get("code") in hard_failure_codes for finding in hard_failures
    ):
        return "FAIL"
    if has_incomplete_performance or has_incomplete_acceptance:
        return "INCONCLUSIVE"
    return "PASS"


def compare_reports(
    baseline: Mapping[str, Any],
    candidate: Mapping[str, Any],
    *,
    paired_runs: int,
    require_all_owners: bool,
    expected_owners: Sequence[str] | None = None,
) -> dict[str, Any]:
    paired_runs = int(paired_runs)
    if paired_runs < 1:
        raise ValueError("paired_runs must be >= 1")
    baseline_owners = _owner_records(baseline)
    candidate_owners = _owner_records(candidate)
    baseline_identity_name, _ = _report_identity_section(baseline)
    candidate_identity_name, _ = _report_identity_section(candidate)
    identity_name = (
        "comparison_identity"
        if baseline_identity_name == candidate_identity_name == "comparison_identity"
        else "identity"
    )
    identity_difference = _required_section_difference(baseline, candidate, identity_name)
    workload_difference = _required_section_difference(baseline, candidate, "workload")
    owner_difference = _owner_set_difference(
        baseline_owners,
        candidate_owners,
        require_all_owners=require_all_owners,
    )
    expected_owner_difference = _expected_owner_difference(
        expected_owners,
        baseline_owners,
        candidate_owners,
    )
    digest_findings = _collect_digest_findings(baseline_owners, candidate_owners)
    performance = _compare_performance(
        baseline_owners,
        candidate_owners,
        paired_runs=paired_runs,
    )
    hard_failures = _report_status_findings(baseline, candidate)
    hard_failures.extend(
        {
            "code": code,
            "difference": difference,
        }
        for code, difference in (
            ("identity_mismatch", identity_difference),
            ("workload_mismatch", workload_difference),
            ("owner_set_mismatch", owner_difference),
            ("expected_owner_set_mismatch", expected_owner_difference),
        )
        if difference is not None
    )
    hard_failures.extend(digest_findings)
    hard_failures.extend(performance.get("findings", ()))
    status = _acceptance_status(hard_failures, performance)
    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "report_kind": (
            WEB_REPORT_KIND
            if baseline.get("report_kind") == WEB_REPORT_KIND
            or candidate.get("report_kind") == WEB_REPORT_KIND
            else "rewrite_acceptance"
        ),
        "status": status,
        "ok": status == "PASS",
        "paired_runs": paired_runs,
        "identity_match": identity_difference is None,
        "workload_match": workload_difference is None,
        "owner_set_match": owner_difference is None,
        "financial_exact": not digest_findings,
        "performance": performance,
        "findings": hard_failures,
    }


__all__ = ["REPORT_SCHEMA_VERSION", "compare_reports"]
