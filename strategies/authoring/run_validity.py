"""One data-only validity decision for canonical runs and Web consumers.

Execution completion, financial validity and target attainment are separate.
Only fixed reason codes cross the public disclosure boundary.
"""

from __future__ import annotations

import math
from collections.abc import Mapping

INVALID_REASONS = frozenset(
    {
        "run_not_completed",
        "compile_failed",
        "security_failed",
        "static_check_failed",
        "causality_failed",
        "audit_failed",
        "audit_unavailable",
        "contract_failed",
        "request_mismatch",
        "execution_mismatch",
        "portfolio_mismatch",
        "single_value_invalid",
    }
)


def _mapping(value: object) -> Mapping:
    return value if isinstance(value, Mapping) else {}


def finite_number(value: object) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except (OverflowError, ValueError):
        return False


def assess_run(
    summary: Mapping,
    *,
    request: Mapping | None = None,
    execution_overrides: Mapping | None = None,
    resolved_execution=None,
) -> dict:
    """Recompute validity from evidence, never trust a stored success flag alone."""
    summary = _mapping(summary)
    reasons: list[str] = []
    if summary.get("ok") is not True or summary.get("status") != "completed":
        reasons.append("run_not_completed")
    static = _mapping(summary.get("static_check"))
    for phase in ("compile", "security"):
        check = _mapping(static.get(phase))
        if check.get("ok") is False or check.get("status") == "fail":
            reasons.append(f"{phase}_failed")
    reports = static.get("reports")
    for report in reports if isinstance(reports, list) else ():
        for issue in _mapping(report).get("issues", ()) or ():
            issue = _mapping(issue)
            if issue.get("severity") == "error":
                code = str(issue.get("code", ""))
                reasons.append("causality_failed" if code.startswith("future_data_") else "static_check_failed")
    audit = _mapping(summary.get("audit"))
    if audit.get("status") not in {"pass", "warn"}:
        reasons.append("audit_failed" if audit.get("status") == "fail" else "audit_unavailable")
    contract = _mapping(summary.get("contract_check"))
    if contract.get("ok") is not True:
        reasons.append("contract_failed")

    measured = _mapping(summary.get("request"))
    execution = _mapping(summary.get("execution_contract"))
    expected = _mapping(request)
    for field, alias in (("start_time", "start_date"), ("end_time", "end_date")):
        wanted = expected.get(alias, expected.get(field))
        if wanted is not None and measured.get(field) != wanted:
            reasons.append("request_mismatch")
    if execution_overrides is not None and any(
        execution.get(key) != value for key, value in execution_overrides.items()
    ):
        reasons.append("execution_mismatch")
    mode = expected.get("run_mode", execution.get("run.run_mode", "curve"))
    if resolved_execution is None and summary.get("status") == "completed":
        reasons.append("execution_mismatch")
    recorded_profile = summary.get("execution_profile")
    if resolved_execution is not None and recorded_profile is not None:
        profile = resolved_execution.to_dict()
        if (
            not isinstance(recorded_profile, Mapping)
            or set(recorded_profile) != set(profile)
            or any(
                type(recorded_profile[key]) is not type(value) or recorded_profile[key] != value
                for key, value in profile.items()
            )
        ):
            reasons.append("execution_mismatch")
    declared_engine = expected.get("portfolio_engine", execution.get("portfolio.engine"))
    if resolved_execution is not None and (
        mode != resolved_execution.run_mode
        or (mode != "single" and declared_engine is not None and declared_engine != resolved_execution.engine_id)
    ):
        reasons.append("execution_mismatch")
    if mode != "single" and resolved_execution is not None and resolved_execution.decision_kind == "signal":
        spec = _mapping(summary.get("strategy_spec"))
        if any(key in expected and spec.get(key) != expected[key] for key in ("portfolio_num_j", "portfolio_num_i")):
            reasons.append("portfolio_mismatch")
    if resolved_execution is not None and resolved_execution.uses_strategy_weights:
        construction = _mapping(summary.get("portfolio_construction"))
        if any(
            key in expected and construction.get(key) != expected[key]
            for key in ("target_exposure", "max_positions", "rebalance_frequency")
        ):
            reasons.append("portfolio_mismatch")
    metrics = _mapping(summary.get("metrics"))
    if mode == "single":
        value = metrics.get("final_net_value")
        if not finite_number(value) or value <= 0:
            reasons.append("single_value_invalid")

    valid = not reasons
    objective = _mapping(summary.get("objective"))
    targets = expected or _mapping(measured.get("objective"))
    targets_present = any(
        targets.get(key) is not None for key in ("min_return", "max_drawdown", "min_win_rate", "min_slots")
    )
    targets_met = objective.get("passed") is True
    for key, metric, maximum in (
        ("min_return", "cum_return", False),
        ("max_drawdown", "max_drawdown", True),
        ("min_win_rate", "actual_segment_win_rate", False),
    ):
        threshold = targets.get(key)
        if threshold is None:
            continue
        value = metrics.get(metric)
        if not finite_number(threshold) or not finite_number(value):
            targets_met = False
        elif metric != "cum_return" and not 0 <= value <= 1:
            targets_met = False
        elif (value > threshold) if maximum else (value < threshold):
            targets_met = False
    slots = targets.get("min_slots")
    if isinstance(slots, Mapping):
        spec = _mapping(summary.get("strategy_spec"))
        for key in ("portfolio_num_j", "portfolio_num_i"):
            actual, minimum = spec.get(key), slots.get(key)
            if not finite_number(actual) or not finite_number(minimum) or actual < minimum:
                targets_met = False
    passed = valid and targets_met and mode != "single"
    return {
        "validity_version": "1",
        "run_valid": valid,
        "invalid_reasons": sorted(set(reasons)),
        "targets_met": targets_met if valid and (targets_present or objective.get("passed") is not None) else None,
        "qualified": passed,
        "iteration_status": "invalid" if not valid else "passed" if passed else "unmet" if targets_present else "valid",
        "performance_analysis_allowed": valid,
    }


def attach_run_validity(payload: dict, *, resolved_execution=None) -> dict:
    payload.update(assess_run(payload, resolved_execution=resolved_execution))
    if payload.get("status") == "completed" and not payload["run_valid"]:
        payload.update(
            suggested_decision="reject",
            suggested_next_action="fix_strategy_and_retry",
            promotable=False,
            promotion_ready=False,
        )
    elif payload["targets_met"] is False:
        payload.update(
            suggested_decision="iterate",
            suggested_next_action="revise_strategy",
            promotable=False,
            promotion_ready=False,
        )
    elif payload["iteration_status"] == "passed":
        request = _mapping(payload.get("request"))
        static = _mapping(payload.get("static_check"))
        promotion_requested = (
            request.get("promotion_check") is True
            or request.get("static_check_profile") == "promotion"
            or static.get("profile") == "promotion"
        )
        if not promotion_requested:
            payload.update(
                suggested_decision="stop",
                suggested_next_action="stop_and_preserve",
                suggested_decision_reason="first_valid_target_pass",
                suggested_decision_reasons=["first_valid_target_pass"],
                promotable=False,
                promotion_ready=False,
            )
    return payload


def public_validity(value: Mapping, *, valid: bool, qualified: bool) -> dict:
    """Project persisted feedback without exposing arbitrary error strings."""
    incoming = value.get("invalid_reasons")
    reasons = (
        sorted({code for code in incoming if isinstance(code, str) and code in INVALID_REASONS})
        if isinstance(incoming, list)
        else []
    )
    return {
        "run_valid": bool(valid),
        "invalid_reasons": [] if valid else reasons or ["run_not_completed"],
        "targets_met": value.get("targets_met") if valid and type(value.get("targets_met")) is bool else None,
        "iteration_status": "invalid"
        if not valid
        else "passed"
        if qualified
        else "unmet"
        if value.get("targets_met") is False
        else "valid",
    }
