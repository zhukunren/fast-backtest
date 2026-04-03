from __future__ import annotations

from typing import Any, Mapping

from .common import get_nested_value, to_float
from .models import StrategyValidationGate, StrategyValidationProtocol


def _threshold_passes(*, actual: Any, op: str, expected: float) -> tuple[bool, str]:
    actual_num = to_float(actual)
    if actual_num is None:
        return False, "value_unavailable"
    if op == ">=":
        return actual_num >= expected, ""
    if op == ">":
        return actual_num > expected, ""
    if op == "<=":
        return actual_num <= expected, ""
    if op == "<":
        return actual_num < expected, ""
    if op == "==":
        return actual_num == expected, ""
    if op == "!=":
        return actual_num != expected, ""
    return False, f"unsupported_op:{op}"


def _relative_drop(base_value: Any, actual_value: Any) -> tuple[float | None, str]:
    base_num = to_float(base_value)
    actual_num = to_float(actual_value)
    if base_num is None or actual_num is None:
        return None, "value_unavailable"
    if base_num == 0:
        if actual_num == 0:
            return 0.0, ""
        return None, "base_value_zero"
    drop = max(0.0, (base_num - actual_num) / abs(base_num))
    return float(drop), ""


def evaluate_gates(
    case_results: Mapping[str, dict[str, Any]],
    gates: tuple[StrategyValidationGate, ...],
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for gate in gates:
        case_payload = case_results.get(gate.case) or {}
        actual_value = get_nested_value(case_payload, gate.path)
        record: dict[str, Any] = {
            "name": gate.name,
            "kind": gate.kind,
            "level": gate.level,
            "description": gate.description,
            "case": gate.case,
            "path": gate.path,
            "display_path": f"{gate.case}.{gate.path}",
            "status": "FAIL",
            "passed": False,
            "actual": actual_value,
            "expected": gate.value,
            "op": gate.op,
            "base_case": gate.base_case,
            "base_value": None,
            "relative_drop": None,
            "error": "",
        }
        if gate.kind == "threshold":
            passed, error = _threshold_passes(actual=actual_value, op=gate.op, expected=gate.value)
            record["passed"] = passed
            record["status"] = "PASS" if passed else "FAIL"
            record["error"] = error
            results.append(record)
            continue

        base_payload = case_results.get(gate.base_case) or {}
        base_value = get_nested_value(base_payload, gate.path)
        relative_drop, error = _relative_drop(base_value, actual_value)
        record["base_value"] = base_value
        record["relative_drop"] = relative_drop
        record["error"] = error
        passed = relative_drop is not None and relative_drop <= gate.value
        record["passed"] = passed
        record["status"] = "PASS" if passed else "FAIL"
        results.append(record)
    return results


def build_verdict(
    case_results: Mapping[str, dict[str, Any]],
    gate_results: list[dict[str, Any]],
    protocol: StrategyValidationProtocol,
) -> dict[str, Any]:
    failed_required_cases = [
        {
            "case": name,
            "status": str(case_result.get("status") or ""),
            "error": str(case_result.get("error") or ""),
        }
        for name, case_result in case_results.items()
        if bool(case_result.get("gate_required", True)) and str(case_result.get("status") or "") != "completed"
    ]
    failed_hard_gates = [
        item
        for item in gate_results
        if str(item.get("level") or "hard") == "hard" and not bool(item.get("passed"))
    ]
    failed_warn_gates = [
        item
        for item in gate_results
        if str(item.get("level") or "hard") == "warn" and not bool(item.get("passed"))
    ]
    passed = not failed_required_cases and not failed_hard_gates
    return {
        "passed": passed,
        "decision": "PASS" if passed else "REJECT",
        "promotion_target": protocol.promotion_target,
        "required_case_failures": failed_required_cases,
        "hard_gate_failures": failed_hard_gates,
        "warn_gate_failures": failed_warn_gates,
        "required_case_count": sum(1 for item in case_results.values() if bool(item.get("gate_required", True))),
        "hard_gate_count": sum(1 for item in gate_results if str(item.get("level") or "hard") == "hard"),
        "warn_gate_count": sum(1 for item in gate_results if str(item.get("level") or "hard") == "warn"),
    }


__all__ = ["build_verdict", "evaluate_gates"]
