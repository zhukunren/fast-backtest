"""Pure objective checks and advisory feedback for the strategy backtest CLI.

No runtime/session or artifact I/O dependencies belong here.
"""

from __future__ import annotations

from typing import Any, Mapping

FIRST_CLASS_EVIDENCE = ("source_code", "run_metadata", "logs", "csv_artifacts", "json_artifacts")


def _status_value(payload: Mapping[str, Any] | None) -> str:
    if not isinstance(payload, Mapping):
        return ""
    return str(payload.get("status") or "").strip().casefold()


def _contract_has_errors(contract_check: Mapping[str, Any] | None) -> bool:
    if not isinstance(contract_check, Mapping):
        return False
    issues = contract_check.get("issues")
    return isinstance(issues, list) and any(
        str(item.get("severity") or "").casefold() == "error" for item in issues if isinstance(item, dict)
    )


def _derive_iteration_suggestion(
    *,
    runtime_ok: bool,
    objective: Mapping[str, Any] | None,
    contract_check: Mapping[str, Any] | None,
    audit: Mapping[str, Any] | None,
    robustness: Mapping[str, Any] | None,
) -> dict[str, Any]:
    reasons: list[str] = []
    objective = objective if isinstance(objective, Mapping) else {}
    contract_check = contract_check if isinstance(contract_check, Mapping) else {}
    audit = audit if isinstance(audit, Mapping) else {}
    robustness = robustness if isinstance(robustness, Mapping) else {}

    reason = ""
    promotable = False
    if not runtime_ok:
        decision, next_action = "reject", "fix_strategy_and_retry"
        reason = "backtest did not produce a usable result"
        reasons.append("runtime_failed")
    elif objective.get("passed") is False:
        unmet = objective.get("unmet")
        if isinstance(unmet, list) and unmet:
            reasons.append("objective_unmet=" + ",".join(str(item) for item in unmet))
        else:
            reasons.append("objective_unmet")
        decision, next_action = "iterate", "revise_strategy"
    else:
        contract_status = _status_value(contract_check)
        audit_status = _status_value(audit)
        robustness_status = _status_value(robustness)
        if contract_status == "fail" or _contract_has_errors(contract_check) or contract_check.get("ok") is False:
            reasons.append(f"contract={contract_status or 'fail'}")
            decision, next_action = "reject", "fix_contract"
        elif audit_status == "fail":
            reasons.append("audit=fail")
            decision, next_action = "reject", "inspect_audit"
        else:
            if objective.get("passed") is None:
                reasons.append("objective_not_requested")
            if not audit_status:
                reasons.append("audit_unavailable")
            elif audit_status == "warn":
                reasons.append("audit=warn")
            if contract_status == "warn":
                reasons.append("contract=warn")
            if not robustness_status:
                reasons.append("robustness_unavailable")
            elif robustness_status in {"warn", "missing"}:
                reasons.append(f"robustness={robustness_status}")
            if reasons:
                decision, next_action = "watch", "inspect_protocol_evidence"
            else:
                decision, next_action = "promote_candidate", "promotion_review"
                reason = "objective and protocol checks passed"
                reasons.append("objective_and_protocol_passed")
                promotable = True
    return {
        "suggested_decision": decision,
        "suggested_decision_reason": reason or "; ".join(reasons),
        "suggested_decision_reasons": reasons,
        "suggested_next_action": next_action,
        "promotable": promotable,
    }


def _with_advisory_suggestion_fields(payload: Mapping[str, Any]) -> dict[str, Any]:
    out = dict(payload)
    out["decision_authority"] = "advisory"
    out["codex_override_allowed"] = True
    out["evidence_policy"] = {
        "json_artifacts_role": "stable_index",
        "first_class_evidence": list(FIRST_CLASS_EVIDENCE),
        "codex_may_inspect_full_workspace": True,
        "override_requires_reason": True,
        "promotion_profile_scope": "promotion_or_release",
    }
    return out


def _failure_iteration_suggestion(*, status: str, reason: str) -> dict[str, Any]:
    suggested_next_action = "fix_request"
    if status in {
        "backtest_failed",
        "compile_failed",
        "framework_import_failed",
        "import_failed",
        "loader_failed",
        "runtime_exception",
        "static_check_failed",
        "failed",
    }:
        suggested_next_action = "fix_strategy_and_retry"
    elif status in {"promotion_check_failed", "promotion_contract_failed"}:
        suggested_next_action = "complete_promotion_requirements"
    elif status == "security_check_failed":
        suggested_next_action = "remove_unsafe_source_constructs"
    elif status == "precheck_failed":
        suggested_next_action = "fix_precheck"
    return {
        "suggested_decision": "reject",
        "suggested_decision_reason": str(reason or status),
        "suggested_decision_reasons": [str(status or "failed")],
        "suggested_next_action": suggested_next_action,
        "promotable": False,
    }


def parse_min_slots(raw: str) -> tuple[int, int] | None:
    text = str(raw or "").strip().lower()
    if not text:
        return None
    normalized = text.replace("*", "x").replace(",", "x")
    left, sep, right = normalized.partition("x")
    if not sep:
        raise ValueError("--min-slots must use JxI format, for example 2x2")
    min_j = int(left.strip())
    min_i = int(right.strip())
    if min_j < 1 or min_i < 1:
        raise ValueError("--min-slots values must be >= 1")
    return min_j, min_i


def evaluate_objective(
    *,
    metrics: Mapping[str, Any],
    strategy_spec: Mapping[str, Any],
    min_return: float | None = None,
    max_drawdown: float | None = None,
    min_win_rate: float | None = None,
    min_slots: tuple[int, int] | None = None,
) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    def _add(name: str, actual: Any, op: str, threshold: Any, passed: bool) -> None:
        checks.append({"name": name, "actual": actual, "operator": op, "threshold": threshold, "passed": bool(passed)})

    if min_return is not None:
        actual = metrics.get("cum_return")
        _add("cum_return", actual, ">=", min_return, actual is not None and float(actual) >= float(min_return))
    if max_drawdown is not None:
        actual = metrics.get("max_drawdown")
        _add("max_drawdown", actual, "<=", max_drawdown, actual is not None and float(actual) <= float(max_drawdown))
    if min_win_rate is not None:
        actual = metrics.get("actual_segment_win_rate")
        _add(
            "actual_segment_win_rate",
            actual,
            ">=",
            min_win_rate,
            actual is not None and float(actual) >= float(min_win_rate),
        )
    if min_slots is not None:
        min_j, min_i = min_slots
        actual_j = strategy_spec.get("portfolio_num_j")
        actual_i = strategy_spec.get("portfolio_num_i")
        passed = actual_j is not None and actual_i is not None and int(actual_j) >= min_j and int(actual_i) >= min_i
        _add(
            "portfolio_slots",
            {"portfolio_num_j": actual_j, "portfolio_num_i": actual_i},
            ">=",
            {"portfolio_num_j": min_j, "portfolio_num_i": min_i},
            passed,
        )

    requested = {
        "min_return": min_return,
        "max_drawdown": max_drawdown,
        "min_win_rate": min_win_rate,
        "min_slots": None if min_slots is None else {"portfolio_num_j": min_slots[0], "portfolio_num_i": min_slots[1]},
    }
    requested = {key: value for key, value in requested.items() if value is not None}
    unmet = [item["name"] for item in checks if not item["passed"]]
    return {"requested": requested, "checks": checks, "passed": None if not checks else not unmet, "unmet": unmet}
