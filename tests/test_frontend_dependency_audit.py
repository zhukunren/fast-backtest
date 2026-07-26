from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from tools import audit_frontend_dependencies as audit_module
from tools.audit_frontend_dependencies import (
    DependencyAuditError,
    audit_frontend_dependencies,
    evaluate_policy,
    parse_npm_audit_report,
)


def _raw_report(*, moderate: int = 0, high: int = 0) -> dict[str, object]:
    total = moderate + high
    vulnerabilities: dict[str, object] = {}
    if high:
        vulnerabilities["unsafe-package"] = {
            "severity": "high",
            "isDirect": True,
            "via": [
                {"source": 1002, "title": "second"},
                {"source": 1001, "title": "first"},
                "transitive-package",
            ],
        }
    if moderate:
        vulnerabilities["moderate-package"] = {
            "severity": "moderate",
            "isDirect": False,
            "via": [{"source": 1003, "title": "moderate"}],
        }
    return {
        "auditReportVersion": 2,
        "vulnerabilities": vulnerabilities,
        "metadata": {
            "vulnerabilities": {
                "info": 0,
                "low": 0,
                "moderate": moderate,
                "high": high,
                "critical": 0,
                "total": total,
            }
        },
    }


def _zero_policy() -> dict[str, object]:
    maximums = {
        "info": 0,
        "low": 0,
        "moderate": 0,
        "high": 0,
        "critical": 0,
    }
    return {
        "schema_version": 1,
        "scopes": {
            "all": {"maximum_vulnerabilities": maximums},
            "production": {"maximum_vulnerabilities": dict(maximums)},
        },
    }


def test_parse_npm_audit_report_emits_deterministic_advisory_details() -> None:
    payload = parse_npm_audit_report(_raw_report(high=1), scope="all")

    assert payload["counts"]["high"] == 1
    assert payload["total"] == 1
    assert payload["packages"] == [
        {
            "name": "unsafe-package",
            "severity": "high",
            "direct": True,
            "advisory_sources": [1001, 1002],
            "via_packages": ["transitive-package"],
        }
    ]


def test_zero_policy_rejects_new_full_and_production_vulnerabilities() -> None:
    reports = {
        "all": parse_npm_audit_report(_raw_report(high=1), scope="all"),
        "production": parse_npm_audit_report(
            _raw_report(moderate=1),
            scope="production",
        ),
    }

    assert evaluate_policy(reports, _zero_policy()) == [
        {
            "kind": "vulnerability_budget_exceeded",
            "scope": "all",
            "severity": "high",
            "actual": 1,
            "maximum": 0,
        },
        {
            "kind": "vulnerability_budget_exceeded",
            "scope": "production",
            "severity": "moderate",
            "actual": 1,
            "maximum": 0,
        },
    ]


def test_parse_npm_audit_report_fails_closed_on_inconsistent_metadata() -> None:
    report = _raw_report()
    metadata = report["metadata"]
    assert isinstance(metadata, dict)
    counts = metadata["vulnerabilities"]
    assert isinstance(counts, dict)
    counts["total"] = 1

    with pytest.raises(DependencyAuditError, match="inconsistent vulnerability total"):
        parse_npm_audit_report(report, scope="all")


def test_dependency_audit_policy_file_is_zero_budget_and_machine_readable() -> None:
    policy_path = (
        Path(__file__).resolve().parents[1]
        / "web"
        / "frontend"
        / "dependency-audit-policy.json"
    )
    policy = json.loads(policy_path.read_text(encoding="utf-8"))

    reports = {
        scope: parse_npm_audit_report(_raw_report(), scope=scope)
        for scope in ("all", "production")
    }
    assert evaluate_policy(reports, policy) == []


def test_audit_frontend_dependencies_runs_full_and_production_scopes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    frontend_root = tmp_path / "frontend"
    frontend_root.mkdir()
    (frontend_root / "package-lock.json").write_text("{}", encoding="utf-8")
    policy_path = tmp_path / "policy.json"
    policy_path.write_text(json.dumps(_zero_policy()), encoding="utf-8")
    commands: list[list[str]] = []

    def fake_run(command: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        assert _kwargs["timeout"] == 300
        commands.append(command)
        return subprocess.CompletedProcess(
            command,
            0,
            stdout=json.dumps(_raw_report()),
            stderr="",
        )

    monkeypatch.setattr(audit_module.subprocess, "run", fake_run)

    payload = audit_frontend_dependencies(
        frontend_root,
        policy_path,
        npm_executable="npm",
    )

    assert payload["ok"] is True
    assert commands == [
        ["npm", "audit", "--json", "--audit-level=info"],
        ["npm", "audit", "--json", "--audit-level=info", "--omit=dev"],
    ]


def test_audit_frontend_dependencies_rejects_inconsistent_npm_exit_status(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    frontend_root = tmp_path / "frontend"
    frontend_root.mkdir()
    (frontend_root / "package-lock.json").write_text("{}", encoding="utf-8")
    policy_path = tmp_path / "policy.json"
    policy_path.write_text(json.dumps(_zero_policy()), encoding="utf-8")

    def fake_run(command: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            command,
            2,
            stdout=json.dumps(_raw_report()),
            stderr="registry unavailable",
        )

    monkeypatch.setattr(audit_module.subprocess, "run", fake_run)

    with pytest.raises(DependencyAuditError, match="unexpected npm audit status"):
        audit_frontend_dependencies(
            frontend_root,
            policy_path,
            npm_executable="npm",
        )


@pytest.mark.parametrize(
    ("raised", "match"),
    [
        (
            subprocess.TimeoutExpired(["npm", "audit"], timeout=300),
            "npm audit timed out for all after 300 seconds",
        ),
        (OSError("executable unavailable"), "could not start npm audit for all"),
    ],
)
def test_audit_frontend_dependencies_fails_closed_when_npm_cannot_complete(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    raised: BaseException,
    match: str,
) -> None:
    frontend_root = tmp_path / "frontend"
    frontend_root.mkdir()
    (frontend_root / "package-lock.json").write_text("{}", encoding="utf-8")
    policy_path = tmp_path / "policy.json"
    policy_path.write_text(json.dumps(_zero_policy()), encoding="utf-8")

    def fake_run(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
        raise raised

    monkeypatch.setattr(audit_module.subprocess, "run", fake_run)

    with pytest.raises(DependencyAuditError, match=match):
        audit_frontend_dependencies(
            frontend_root,
            policy_path,
            npm_executable="npm",
        )
