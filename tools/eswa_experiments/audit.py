"""Go/no-go checks for an executable ESWA protocol."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .protocol import ProtocolError, load_protocol
from .runner_support import _input_identity


def audit_protocol(protocol_path: str | Path) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    path = Path(protocol_path).expanduser().resolve()
    try:
        protocol = load_protocol(path)
    except ProtocolError as exc:
        return {
            "status": "blocked",
            "protocol": str(path),
            "checks": [{"id": "protocol", "status": "fail", "detail": str(exc)}],
        }

    checks.append({"id": "protocol", "status": "pass", "detail": protocol.protocol_sha256})
    objectives = protocol.payload["objectives"]
    if protocol.role == "formal" and len(objectives) < 30:
        checks.append(
            {
                "id": "objective_count",
                "status": "fail",
                "detail": "formal protocols require at least 30 explicit objectives",
            }
        )
    else:
        checks.append({"id": "objective_count", "status": "pass", "detail": len(objectives)})
    if protocol.role == "formal" and protocol.replicates < 3:
        checks.append(
            {
                "id": "replicates",
                "status": "fail",
                "detail": "formal protocols require at least 3 replicates per objective and condition",
            }
        )
    else:
        checks.append({"id": "replicates", "status": "pass", "detail": protocol.replicates})
    operator_failures: list[str] = []
    if protocol.role == "formal":
        for condition in protocol.payload["conditions"]:
            operator = str(condition.get("operator") or "").strip().casefold()
            condition_id = str(condition.get("id") or "")
            if condition_id in {"one_shot", "iterative"} and operator != "external_llm":
                operator_failures.append(f"{condition_id} must use external_llm")
            if operator == "external_llm" and not condition.get("command"):
                operator_failures.append(f"{condition_id} is missing an external operator command")
    checks.append(
        {
            "id": "operator",
            "status": "fail" if operator_failures else "pass",
            "detail": operator_failures or "formal operator identities are explicit",
        }
    )
    if int(protocol.payload["statistics"]["primary_budget"]) not in protocol.budgets:
        checks.append(
            {"id": "primary_budget", "status": "fail", "detail": "statistics.primary_budget is not one of budgets"}
        )
    else:
        checks.append(
            {"id": "primary_budget", "status": "pass", "detail": protocol.payload["statistics"]["primary_budget"]}
        )
    try:
        identity, codes = _input_identity(protocol, path)
        checks.append({"id": "input_identity", "status": "pass", "detail": identity})
        checks.append(
            {
                "id": "universe",
                "status": "pass",
                "detail": {"count": len(codes), "sha256": identity["universe"]["sha256"]},
            }
        )
    except ProtocolError as exc:
        checks.append({"id": "input_identity", "status": "fail", "detail": str(exc)})
        identity = {}

    if protocol.role == "pilot" and not bool(protocol.payload["data"].get("pit_required")):
        checks.append(
            {
                "id": "research_boundary",
                "status": "warn",
                "detail": "pilot protocol does not establish point-in-time universe evidence",
            }
        )
    else:
        checks.append({"id": "research_boundary", "status": "pass", "detail": "PIT snapshot is required by protocol"})
    failures = [item for item in checks if item["status"] == "fail"]
    status = "blocked" if failures else "ready"
    return {
        "status": status,
        "protocol": str(path),
        "protocol_id": protocol.protocol_id,
        "experiment_id": protocol.experiment_id,
        "protocol_sha256": protocol.protocol_sha256,
        "checks": checks,
        "input_identity": identity,
    }


__all__ = ["audit_protocol"]
