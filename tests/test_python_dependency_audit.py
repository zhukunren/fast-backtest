from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from tools import audit_python_dependencies as audit_module
from tools.audit_python_dependencies import (
    PythonDependencyAuditError,
    audit_python_dependencies,
    load_zero_vulnerability_policy,
    parse_pip_audit_report,
)


def _raw_report(*, vulnerable: bool = False) -> dict[str, object]:
    vulnerabilities: list[dict[str, object]] = []
    if vulnerable:
        vulnerabilities.append(
            {"id": "PYSEC-2099-1", "fix_versions": ["1.1"], "aliases": ["GHSA-test", "CVE-2099-0001"]}
        )
    return {"dependencies": [{"name": "Demo_Package", "version": "1.0", "vulns": vulnerabilities}], "fixes": []}


def _write_inputs(tmp_path: Path) -> tuple[Path, Path]:
    constraints = tmp_path / "constraints.txt"
    constraints.write_text("demo-package==1.0\n", encoding="utf-8")
    policy = tmp_path / "policy.json"
    policy.write_text(json.dumps({"schema_version": 1, "maximum_vulnerabilities": 0}), encoding="utf-8")
    return constraints, policy


def test_parse_report_normalizes_names_and_emits_vulnerability_details() -> None:
    report = parse_pip_audit_report(_raw_report(vulnerable=True), expected_pins={"demo-package": "1.0"})

    assert report["vulnerability_count"] == 1
    assert report["vulnerable_package_count"] == 1
    assert report["dependencies"] == [
        {
            "name": "demo-package",
            "version": "1.0",
            "vulnerabilities": [
                {"id": "PYSEC-2099-1", "aliases": ["CVE-2099-0001", "GHSA-test"], "fix_versions": ["1.1"]}
            ],
        }
    ]


@pytest.mark.parametrize(
    ("report", "match"),
    [
        ({"dependencies": [], "fixes": []}, "does not match constraints"),
        ({"dependencies": "invalid", "fixes": []}, "must be a JSON array"),
        ({"dependencies": [], "fixes": [{}]}, "must be an empty JSON array"),
    ],
)
def test_parse_report_fails_closed_on_incomplete_or_invalid_reports(report: object, match: str) -> None:
    with pytest.raises(PythonDependencyAuditError, match=match):
        parse_pip_audit_report(report, expected_pins={"demo-package": "1.0"})


@pytest.mark.parametrize(
    "skip_reason", ["dependency is not available from the vulnerability service", "", {"reason": "unknown"}]
)
def test_parse_report_fails_closed_on_unaudited_dependencies(skip_reason: object) -> None:
    report = _raw_report()
    dependency = report["dependencies"][0]
    assert isinstance(dependency, dict)
    dependency["skip_reason"] = skip_reason

    with pytest.raises(PythonDependencyAuditError, match="not audited|invalid skip_reason"):
        parse_pip_audit_report(report, expected_pins={"demo-package": "1.0"})


def test_parse_report_allows_explicit_null_skip_reason() -> None:
    report = _raw_report()
    dependency = report["dependencies"][0]
    assert isinstance(dependency, dict)
    dependency["skip_reason"] = None

    parsed = parse_pip_audit_report(report, expected_pins={"demo-package": "1.0"})

    assert parsed["vulnerability_count"] == 0


def test_policy_requires_an_explicit_zero_budget(tmp_path: Path) -> None:
    path = tmp_path / "policy.json"
    path.write_text(json.dumps({"schema_version": 1, "maximum_vulnerabilities": 1}), encoding="utf-8")

    with pytest.raises(PythonDependencyAuditError, match="exactly zero"):
        load_zero_vulnerability_policy(path)


def test_audit_runs_exact_constraints_without_dependency_resolution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    constraints, policy = _write_inputs(tmp_path)
    commands: list[list[str]] = []

    def fake_run(command: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        commands.append(command)
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps(_raw_report()), stderr="")

    monkeypatch.setattr(audit_module.subprocess, "run", fake_run)

    payload = audit_python_dependencies(constraints, policy, python_executable="python")

    assert payload["ok"] is True
    assert commands == [
        [
            "python",
            "-m",
            "pip_audit",
            "--requirement",
            str(constraints.resolve()),
            "--no-deps",
            "--disable-pip",
            "--format",
            "json",
            "--vulnerability-service",
            "osv",
            "--progress-spinner",
            "off",
            "--desc",
            "off",
            "--aliases",
            "on",
            "--timeout",
            "60",
        ]
    ]


def test_audit_retries_a_transient_non_json_network_response(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    constraints, policy = _write_inputs(tmp_path)
    calls: list[list[str]] = []

    def fake_run(command: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        if len(calls) == 1:
            return subprocess.CompletedProcess(command, 2, stdout="", stderr="temporary OSV connection reset")
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps(_raw_report()), stderr="")

    monkeypatch.setattr(audit_module.subprocess, "run", fake_run)

    payload = audit_python_dependencies(constraints, policy, python_executable="python")

    assert payload["ok"] is True
    assert len(calls) == 2


def test_audit_falls_back_to_osv_querybatch_when_pip_audit_is_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    constraints, policy = _write_inputs(tmp_path)
    pip_audit_calls: list[list[str]] = []
    batch_requests = []

    def fake_run(command: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        pip_audit_calls.append(command)
        return subprocess.CompletedProcess(command, 2, stdout="", stderr="temporary OSV connection reset")

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def read(self) -> bytes:
            return b'{"results":[{}]}'

    def fake_urlopen(request, *, timeout: int):
        batch_requests.append((request, timeout))
        return FakeResponse()

    monkeypatch.setattr(audit_module.subprocess, "run", fake_run)
    monkeypatch.setattr(audit_module.urllib_request, "urlopen", fake_urlopen)

    payload = audit_python_dependencies(constraints, policy, python_executable="python")

    assert payload["ok"] is True
    assert payload["audit_backend"] == "osv-querybatch-fallback"
    assert len(pip_audit_calls) == audit_module.PIP_AUDIT_MAX_ATTEMPTS
    assert len(batch_requests) == 1
    request, timeout = batch_requests[0]
    assert timeout == audit_module.PIP_AUDIT_REQUEST_TIMEOUT_SEC
    assert request.full_url == audit_module.OSV_QUERYBATCH_URL
    assert json.loads(request.data) == {
        "queries": [{"package": {"name": "demo-package", "ecosystem": "PyPI"}, "version": "1.0"}]
    }


def test_audit_rejects_vulnerabilities_under_zero_budget(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    constraints, policy = _write_inputs(tmp_path)

    def fake_run(command: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, 1, stdout=json.dumps(_raw_report(vulnerable=True)), stderr="")

    monkeypatch.setattr(audit_module.subprocess, "run", fake_run)

    payload = audit_python_dependencies(constraints, policy, python_executable="python")

    assert payload["ok"] is False
    assert payload["violations"] == [{"kind": "vulnerability_budget_exceeded", "actual": 1, "maximum": 0}]


@pytest.mark.parametrize(
    ("returncode", "stdout", "match"),
    [
        (2, "", "invalid JSON"),
        (2, json.dumps(_raw_report()), "unexpected pip-audit status"),
        (0, json.dumps(_raw_report(vulnerable=True)), "unexpected pip-audit status"),
    ],
)
def test_audit_fails_closed_on_network_json_or_exit_status_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, returncode: int, stdout: str, match: str
) -> None:
    constraints, policy = _write_inputs(tmp_path)

    def fake_run(command: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, returncode, stdout=stdout, stderr="registry unavailable")

    monkeypatch.setattr(audit_module.subprocess, "run", fake_run)
    monkeypatch.setattr(
        audit_module.urllib_request,
        "urlopen",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("OSV unavailable")),
    )

    with pytest.raises(PythonDependencyAuditError, match=match):
        audit_python_dependencies(constraints, policy, python_executable="python")


def test_audit_fails_closed_on_network_timeout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    constraints, policy = _write_inputs(tmp_path)

    def fake_run(command: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(command, timeout=300)

    monkeypatch.setattr(audit_module.subprocess, "run", fake_run)

    with pytest.raises(PythonDependencyAuditError, match="timed out"):
        audit_python_dependencies(constraints, policy, python_executable="python")


def test_checked_in_policy_is_machine_readable_zero_budget() -> None:
    policy_path = Path(__file__).resolve().parents[1] / "config/python-dependency-audit-policy.json"

    assert load_zero_vulnerability_policy(policy_path) == {"schema_version": 1, "maximum_vulnerabilities": 0}


@pytest.mark.parametrize("malformed", [None, "identity", "affected", "pagination", "network"])
def test_osv_batch_ids_require_full_details_and_never_become_a_clean_report(tmp_path, monkeypatch, malformed):
    constraints, policy = _write_inputs(tmp_path)
    calls = []

    def unavailable(command, **kwargs):
        return subprocess.CompletedProcess(command, 2, stdout="", stderr="unavailable")

    class Response:
        def __init__(self, value):
            self.value = value

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def read(self):
            return json.dumps(self.value).encode()

    def open_request(request, **kwargs):
        calls.append(request.full_url)
        if request.full_url == audit_module.OSV_QUERYBATCH_URL:
            result = {"vulns": [{"id": "GHSA-fixture", "modified": "2026-10-12T00:00:00Z"}]}
            if malformed == "pagination":
                result["next_page_token"] = "next"
            return Response({"results": [result]})
        if malformed == "network":
            raise OSError("detail unavailable")
        record = {
            "id": "wrong" if malformed == "identity" else "GHSA-fixture",
            "aliases": ["CVE-fixture"],
            "affected": [
                {
                    "package": {"name": "demo-package", "ecosystem": "PyPI"},
                    "ranges": [{"type": "ECOSYSTEM", "events": [{"introduced": "0"}, {"fixed": "2.0"}]}],
                }
            ],
        }
        if malformed == "affected":
            record.pop("affected")
        return Response(record)

    monkeypatch.setattr(audit_module.subprocess, "run", unavailable)
    monkeypatch.setattr(audit_module.urllib_request, "urlopen", open_request)
    if malformed:
        with pytest.raises(PythonDependencyAuditError):
            audit_python_dependencies(constraints, policy)
    else:
        report = audit_python_dependencies(constraints, policy)
        assert report["ok"] is False
        assert report["report"]["vulnerability_count"] == 1
        assert report["report"]["dependencies"][0]["vulnerabilities"][0]["fix_versions"] == ["2.0"]
        assert audit_module.OSV_VULNERABILITY_URL + "GHSA-fixture" in calls
