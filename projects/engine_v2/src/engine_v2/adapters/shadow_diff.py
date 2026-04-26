"""Shadow diff helpers for Engine V2 shadow runs."""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from engine_v2.adapters.shadow_contracts import ShadowCase, ShadowEvidenceExpectation
from engine_v2.adapters.shadow_utils import (
    _MISSING,
    _evidence_matches,
    _resolve_path,
    _to_jsonable,
    _values_match,
)


def _build_shadow_diff(
    *,
    case: ShadowCase,
    v1_result: Mapping[str, Any] | None,
    v2_result: Mapping[str, Any] | None,
) -> dict[str, Any]:
    if v1_result is None or v2_result is None:
        raise ValueError("v2_shadow diff requires both v1_result and v2_result.")

    summary_checks = [
        _compare_scalar(
            field="total_return",
            v1_value=v1_result["summary"].get("total_return"),
            v2_value=v2_result["summary"].get("total_return"),
            comparison_type=case.comparison_type,
            explanation="Compare normalized total return from the shared fixed slice.",
        ),
        _compare_scalar(
            field="end_equity",
            v1_value=v1_result["summary"].get("end_equity"),
            v2_value=v2_result["summary"].get("end_equity"),
            comparison_type=case.comparison_type,
            explanation="Compare final equity on the shared fixed slice.",
        ),
        _compare_scalar(
            field="max_drawdown",
            v1_value=v1_result["summary"].get("max_drawdown"),
            v2_value=v2_result["summary"].get("max_drawdown"),
            comparison_type=case.comparison_type,
            explanation="Compare drawdown summary from the same input window.",
        ),
    ]
    curve_section = _compare_curve_section(
        comparison_type=case.comparison_type,
        v1_curve=v1_result.get("curve", ()),
        v2_curve=v2_result.get("curve", ()),
    )
    sections = {
        "summary": {
            "category": _dominant_category(summary_checks),
            "status": _section_status(summary_checks),
            "checks": summary_checks,
        },
        "orders": _compare_record_sequence_section(
            section_name="orders",
            comparison_type=case.comparison_type,
            v1_records=v1_result.get("orders", ()),
            v2_records=v2_result.get("orders", ()),
            field_paths=(
                "side",
                "quantity",
                "order_type",
                "tif",
            ),
            explanation="Compare the minimal repo-local broker-order facts bridged from the fixed V1 slice.",
        ),
        "fills": _compare_record_sequence_section(
            section_name="fills",
            comparison_type=case.comparison_type,
            v1_records=v1_result.get("fills", ()),
            v2_records=v2_result.get("fills", ()),
            field_paths=(
                "side",
                "quantity",
                "price",
            ),
            explanation="Compare the minimal bridged fill facts from V1 against V2 execution fills.",
        ),
        "events": _compare_record_sequence_section(
            section_name="events",
            comparison_type=case.comparison_type,
            v1_records=v1_result.get("events", ()),
            v2_records=v2_result.get("events", ()),
            field_paths=(
                "event_type",
                "order_id",
                "metadata.target_order_id",
                "metadata.new_requested_quantity",
                "metadata.new_limit_price",
                "metadata.modify_priority_preserved",
            ),
            explanation="Compare the minimal control-event facts bridged from the fixed V1 slice against V2.",
        ),
        "rejections": _compare_record_sequence_section(
            section_name="rejections",
            comparison_type=case.comparison_type,
            v1_records=_sort_shadow_rejections_for_diff(v1_result.get("rejections", ())),
            v2_records=_sort_shadow_rejections_for_diff(v2_result.get("rejections", ())),
            field_paths=("reason_code",),
            explanation="Compare structured rejection counts and reason codes when the fixed slice emits them.",
        ),
        "ledger": _compare_record_sequence_section(
            section_name="ledger",
            comparison_type=case.comparison_type,
            v1_records=v1_result.get("ledger", ()),
            v2_records=v2_result.get("ledger", ()),
            field_paths=(
                "trade_date",
                "equity",
            ),
            explanation="Compare the minimal bridged daily ledger snapshots needed for fixed-case shadow diagnostics.",
        ),
        "curve": curve_section,
    }
    intentional_divergence_explanation = _build_intentional_divergence_explanation(
        case=case,
        v2_result=v2_result,
    )
    unexpected_diff_count = sum(
        1
        for section in sections.values()
        for check in section.get("checks", ())
        if check["category"] == "bug" and check["status"] == "different"
    )
    unexpected_diff_count += sum(
        1
        for check in intentional_divergence_explanation.get("checks", ())
        if check["category"] == "bug" and check["status"] == "different"
    )
    return {
        "case_id": case.case_id,
        "comparison_type": case.comparison_type,
        "unexpected_diff_count": int(unexpected_diff_count),
        "intentional_divergence_explanation": intentional_divergence_explanation or None,
        "sections": sections,
    }


def _compare_curve_section(
    *,
    comparison_type: str,
    v1_curve: Sequence[Mapping[str, Any]],
    v2_curve: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    checks.append(
        _compare_scalar(
            field="curve_length",
            v1_value=len(v1_curve),
            v2_value=len(v2_curve),
            comparison_type=comparison_type,
            explanation="Compare the number of curve points emitted for the fixed slice.",
        )
    )
    min_length = min(len(v1_curve), len(v2_curve))
    for index in range(min_length):
        checks.append(
            _compare_scalar(
                field=f"curve[{index}].trade_date",
                v1_value=v1_curve[index].get("trade_date"),
                v2_value=v2_curve[index].get("trade_date"),
                comparison_type=comparison_type,
                explanation="Compare aligned trade_date values on the equity curve.",
            )
        )
        checks.append(
            _compare_scalar(
                field=f"curve[{index}].equity",
                v1_value=v1_curve[index].get("equity"),
                v2_value=v2_curve[index].get("equity"),
                comparison_type=comparison_type,
                explanation="Compare aligned equity values on the curve.",
            )
        )
    return {
        "category": _dominant_category(checks),
        "status": _section_status(checks),
        "checks": checks,
    }


def _sort_shadow_rejections_for_diff(records: Sequence[Mapping[str, Any]]) -> tuple[Mapping[str, Any], ...]:
    return tuple(
        sorted(
            records,
            key=lambda row: (
                str(row.get("reason_code") or ""),
                str(row.get("order_id") or ""),
                str(row.get("trade_date") or ""),
                str(row.get("rejection_id") or ""),
            ),
        )
    )


def _compare_record_sequence_section(
    *,
    section_name: str,
    comparison_type: str,
    v1_records: Sequence[Mapping[str, Any]],
    v2_records: Sequence[Mapping[str, Any]],
    field_paths: Sequence[str],
    explanation: str,
) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    checks.append(
        _compare_scalar(
            field=f"{section_name}_length",
            v1_value=len(v1_records),
            v2_value=len(v2_records),
            comparison_type=comparison_type,
            explanation=f"{explanation} Compare record count first.",
        )
    )
    min_length = min(len(v1_records), len(v2_records))
    for index in range(min_length):
        for field_path in field_paths:
            checks.append(
                _compare_scalar(
                    field=f"{section_name}[{index}].{field_path}",
                    v1_value=_resolve_path(v1_records[index], field_path),
                    v2_value=_resolve_path(v2_records[index], field_path),
                    comparison_type=comparison_type,
                    explanation=explanation,
                )
            )
    return {
        "category": _dominant_category(checks),
        "status": _section_status(checks),
        "checks": checks,
    }


def _compare_scalar(
    *,
    field: str,
    v1_value: Any,
    v2_value: Any,
    comparison_type: str,
    explanation: str,
) -> dict[str, Any]:
    same = _values_match(v1_value, v2_value)
    category = comparison_type if same else ("bug" if comparison_type == "expected_parity" else "intentional_divergence")
    return {
        "field": field,
        "category": category,
        "status": "match" if same else "different",
        "v1": _to_jsonable(v1_value),
        "v2": _to_jsonable(v2_value),
        "explanation": explanation,
    }


def _build_intentional_divergence_explanation(
    *,
    case: ShadowCase,
    v2_result: Mapping[str, Any],
) -> dict[str, Any]:
    if case.expectation is None:
        return {}
    checks = [
        _evaluate_evidence_check(v2_result=v2_result, check=check)
        for check in case.expectation.evidence_checks
    ]
    return {
        "reason_code": case.expectation.reason_code,
        "summary": case.expectation.summary,
        "status": "verified" if all(check["status"] == "match" for check in checks) else "failed",
        "checks": checks,
    }


def _evaluate_evidence_check(
    *,
    v2_result: Mapping[str, Any],
    check: ShadowEvidenceExpectation,
) -> dict[str, Any]:
    actual = _resolve_path(v2_result, check.path)
    same = _evidence_matches(actual=actual, expected=check.expected, comparison=check.comparison)
    category = "intentional_divergence" if same else "bug"
    return {
        "path": check.path,
        "comparison": check.comparison,
        "expected": _to_jsonable(check.expected),
        "actual": _to_jsonable(actual) if actual is not _MISSING else "<missing>",
        "status": "match" if same else "different",
        "category": category,
        "explanation": check.explanation,
    }


def _unsupported_section(
    *,
    explanation: str,
    reason_code: str,
    required_v1_payload: Sequence[str],
    available_v2_paths: Sequence[str],
    next_enablement: str,
) -> dict[str, Any]:
    return {
        "category": "not_yet_supported",
        "status": "unsupported",
        "checks": (),
        "reason_code": reason_code,
        "explanation": explanation,
        "bridge_gap": {
            "missing_from": "v1_result",
            "v1_current_payload": ("metrics", "trades", "curve"),
            "required_v1_payload": tuple(required_v1_payload),
            "available_v2_paths": tuple(available_v2_paths),
            "next_enablement": next_enablement,
        },
    }


def _dominant_category(checks: Sequence[Mapping[str, Any]]) -> str:
    for preferred in ("bug", "intentional_divergence", "expected_parity"):
        if any(check.get("category") == preferred for check in checks):
            return preferred
    return "expected_parity"


def _section_status(checks: Sequence[Mapping[str, Any]]) -> str:
    return "different" if any(check.get("status") == "different" for check in checks) else "match"

__all__ = ["_build_shadow_diff"]
