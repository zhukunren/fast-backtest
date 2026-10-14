from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib import request as urllib_request

from packaging.utils import canonicalize_name
from packaging.version import InvalidVersion, Version

if TYPE_CHECKING or __package__:
    from tools.audit_ci_constraints import parse_exact_pins
else:
    from audit_ci_constraints import parse_exact_pins

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONSTRAINTS = ROOT / "constraints-ci.txt"
DEFAULT_POLICY = ROOT / "config/python-dependency-audit-policy.json"
PIP_AUDIT_MAX_ATTEMPTS = 3
PIP_AUDIT_REQUEST_TIMEOUT_SEC = 60
OSV_QUERYBATCH_URL = "https://api.osv.dev/v1/querybatch"
OSV_VULNERABILITY_URL = "https://api.osv.dev/v1/vulns/"


class PythonDependencyAuditError(RuntimeError):
    """Raised when pip-audit does not provide a complete, trustworthy report."""


class _PipAuditUnavailableError(PythonDependencyAuditError):
    """Raised when pip-audit exits without a machine-readable report."""


def _require_mapping(value: object, *, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise PythonDependencyAuditError(f"{label} must be a JSON object")
    return value


def _require_string_list(value: object, *, label: str) -> list[str]:
    if not isinstance(value, list) or any(not isinstance(item, str) or not item for item in value):
        raise PythonDependencyAuditError(f"{label} must be a list of non-empty strings")
    return sorted(set(value), key=str.casefold)


def parse_pip_audit_report(raw_report: object, *, expected_pins: dict[str, str]) -> dict[str, Any]:
    report = _require_mapping(raw_report, label="pip-audit report")
    raw_dependencies = report.get("dependencies")
    if not isinstance(raw_dependencies, list):
        raise PythonDependencyAuditError("pip-audit dependencies must be a JSON array")
    fixes = report.get("fixes")
    if not isinstance(fixes, list) or fixes:
        raise PythonDependencyAuditError("pip-audit fixes must be an empty JSON array")

    dependencies: list[dict[str, Any]] = []
    observed: dict[str, str] = {}
    vulnerability_count = 0
    vulnerable_package_count = 0
    for index, raw_dependency in enumerate(raw_dependencies):
        dependency = _require_mapping(raw_dependency, label=f"dependency record {index}")
        raw_name = dependency.get("name")
        version = dependency.get("version")
        if not isinstance(raw_name, str) or not raw_name:
            raise PythonDependencyAuditError(f"dependency record {index} has an invalid name")
        if not isinstance(version, str) or not version:
            raise PythonDependencyAuditError(f"dependency {raw_name!r} has an invalid version")
        name = canonicalize_name(raw_name)
        if name in observed:
            raise PythonDependencyAuditError(f"duplicate dependency record: {name}")
        observed[name] = version

        if "skip_reason" in dependency:
            skip_reason = dependency["skip_reason"]
            if skip_reason is not None:
                if not isinstance(skip_reason, str) or not skip_reason.strip():
                    raise PythonDependencyAuditError(f"dependency {name!r} has an invalid skip_reason")
                raise PythonDependencyAuditError(f"dependency {name!r} was not audited: {skip_reason.strip()}")

        raw_vulnerabilities = dependency.get("vulns")
        if not isinstance(raw_vulnerabilities, list):
            raise PythonDependencyAuditError(f"vulnerabilities for {name} must be a JSON array")
        vulnerabilities: list[dict[str, Any]] = []
        for vulnerability_index, raw_vulnerability in enumerate(raw_vulnerabilities):
            vulnerability = _require_mapping(raw_vulnerability, label=f"vulnerability {vulnerability_index} for {name}")
            vulnerability_id = vulnerability.get("id")
            if not isinstance(vulnerability_id, str) or not vulnerability_id:
                raise PythonDependencyAuditError(f"vulnerability for {name} has an invalid id")
            vulnerabilities.append(
                {
                    "id": vulnerability_id,
                    "aliases": _require_string_list(
                        vulnerability.get("aliases"), label=f"aliases for {name}/{vulnerability_id}"
                    ),
                    "fix_versions": _require_string_list(
                        vulnerability.get("fix_versions"), label=f"fix versions for {name}/{vulnerability_id}"
                    ),
                }
            )
        vulnerabilities.sort(key=lambda item: str(item["id"]).casefold())
        vulnerability_count += len(vulnerabilities)
        vulnerable_package_count += bool(vulnerabilities)
        dependencies.append({"name": name, "version": version, "vulnerabilities": vulnerabilities})

    if observed != expected_pins:
        missing = sorted(set(expected_pins) - set(observed), key=str.casefold)
        unexpected = sorted(set(observed) - set(expected_pins), key=str.casefold)
        mismatched = [
            {"name": name, "expected": expected_pins[name], "observed": observed[name]}
            for name in sorted(set(expected_pins) & set(observed), key=str.casefold)
            if expected_pins[name] != observed[name]
        ]
        raise PythonDependencyAuditError(
            "pip-audit dependency set does not match constraints: "
            f"missing={missing} unexpected={unexpected} mismatched={mismatched}"
        )

    dependencies.sort(key=lambda item: str(item["name"]).casefold())
    return {
        "dependencies": dependencies,
        "dependency_count": len(dependencies),
        "vulnerability_count": vulnerability_count,
        "vulnerable_package_count": vulnerable_package_count,
    }


def load_zero_vulnerability_policy(path: Path) -> dict[str, int]:
    try:
        raw_policy = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PythonDependencyAuditError(f"invalid Python dependency audit policy: {exc}") from exc
    policy = _require_mapping(raw_policy, label="Python dependency audit policy")
    if set(policy) != {"schema_version", "maximum_vulnerabilities"}:
        raise PythonDependencyAuditError("Python dependency audit policy has unexpected fields")
    if policy.get("schema_version") != 1:
        raise PythonDependencyAuditError("Python dependency audit policy schema_version must be 1")
    maximum = policy.get("maximum_vulnerabilities")
    if not isinstance(maximum, int) or isinstance(maximum, bool) or maximum != 0:
        raise PythonDependencyAuditError("maximum_vulnerabilities must be exactly zero")
    return {"schema_version": 1, "maximum_vulnerabilities": maximum}


def _osv_ecosystem_fixed_versions(ranges: object) -> set[str]:
    if not isinstance(ranges, list):
        raise PythonDependencyAuditError("OSV affected package ranges must be a list")
    fixed_versions: set[str] = set()
    for version_range in ranges:
        if not isinstance(version_range, dict):
            raise PythonDependencyAuditError("OSV version range must be an object")
        if version_range.get("type") != "ECOSYSTEM":
            continue
        events = version_range.get("events")
        if not isinstance(events, list):
            raise PythonDependencyAuditError("OSV ecosystem range events must be a list")
        for event in events:
            if not isinstance(event, dict):
                raise PythonDependencyAuditError("OSV ecosystem range event must be an object")
            fixed = event.get("fixed")
            if fixed is None:
                continue
            if not isinstance(fixed, str) or not fixed:
                raise PythonDependencyAuditError("OSV fixed version must be a non-empty string")
            try:
                Version(fixed)
            except InvalidVersion as exc:
                raise PythonDependencyAuditError(f"OSV fixed version is invalid: {fixed!r}") from exc
            fixed_versions.add(fixed)
        return fixed_versions
    return fixed_versions


def _osv_fix_versions(vulnerability: dict[str, Any], *, package_name: str) -> list[str]:
    affected = vulnerability.get("affected")
    if not isinstance(affected, list):
        raise PythonDependencyAuditError("OSV vulnerability is missing its affected package list")

    fixed_versions: set[str] = set()
    for affected_package in affected:
        if not isinstance(affected_package, dict):
            raise PythonDependencyAuditError("OSV affected package entry must be an object")
        package = affected_package.get("package")
        if not isinstance(package, dict):
            raise PythonDependencyAuditError("OSV affected package metadata must be an object")
        name = package.get("name")
        if not isinstance(name, str) or package.get("ecosystem") != "PyPI":
            raise PythonDependencyAuditError("OSV affected package metadata is invalid")
        if canonicalize_name(name) == package_name:
            fixed_versions.update(_osv_ecosystem_fixed_versions(affected_package.get("ranges", [])))
    return sorted(fixed_versions, key=Version)


def _osv_vulnerability_record(raw_vulnerability: object, *, package_name: str) -> dict[str, Any] | None:
    if not isinstance(raw_vulnerability, dict):
        raise PythonDependencyAuditError("OSV vulnerability entry must be an object")
    try:
        schema_version = Version(str(raw_vulnerability.get("schema_version", "1.0.0")))
    except InvalidVersion as exc:
        raise PythonDependencyAuditError("OSV vulnerability schema version is invalid") from exc
    if schema_version.major != 1:
        raise PythonDependencyAuditError(f"unsupported OSV vulnerability schema version: {schema_version}")
    if raw_vulnerability.get("withdrawn") is not None:
        return None
    vulnerability_id = raw_vulnerability.get("id")
    if not isinstance(vulnerability_id, str) or not vulnerability_id:
        raise PythonDependencyAuditError("OSV vulnerability id must be a non-empty string")
    aliases = raw_vulnerability.get("aliases", [])
    if not isinstance(aliases, list) or any(not isinstance(alias, str) or not alias for alias in aliases):
        raise PythonDependencyAuditError("OSV vulnerability aliases must be a list of non-empty strings")
    return {
        "id": vulnerability_id,
        "aliases": aliases,
        "fix_versions": _osv_fix_versions(raw_vulnerability, package_name=package_name),
    }


def _parse_osv_querybatch_report(raw_response: object, *, expected_pins: dict[str, str]) -> dict[str, Any]:
    if not isinstance(raw_response, dict):
        raise PythonDependencyAuditError("OSV querybatch response must be a JSON object")
    results = raw_response.get("results")
    ordered_pins = sorted(expected_pins.items(), key=lambda item: item[0].casefold())
    if not isinstance(results, list) or len(results) != len(ordered_pins):
        raise PythonDependencyAuditError("OSV querybatch result count does not match constraints")

    dependencies: list[dict[str, Any]] = []
    for (name, version), raw_result in zip(ordered_pins, results, strict=True):
        if not isinstance(raw_result, dict):
            raise PythonDependencyAuditError("OSV querybatch result must be an object")
        if raw_result.get("next_page_token"):
            raise PythonDependencyAuditError("OSV querybatch report is incomplete: additional pages required")
        raw_vulnerabilities = raw_result.get("vulns", [])
        if not isinstance(raw_vulnerabilities, list):
            raise PythonDependencyAuditError("OSV querybatch vulnerabilities must be a list")
        vulnerabilities = [
            record
            for raw_vulnerability in raw_vulnerabilities
            if (record := _osv_vulnerability_record(raw_vulnerability, package_name=name)) is not None
        ]
        dependencies.append({"name": name, "version": version, "vulns": vulnerabilities})
    return parse_pip_audit_report({"dependencies": dependencies, "fixes": []}, expected_pins=expected_pins)


def _resolve_osv_vulnerability_details(raw_response: object) -> object:
    """querybatch returns only IDs; retrieve complete records before auditing."""
    if not isinstance(raw_response, dict) or not isinstance(raw_response.get("results"), list):
        raise PythonDependencyAuditError("OSV querybatch response must contain results")
    details: dict[str, dict[str, Any]] = {}
    for result in raw_response["results"]:
        if not isinstance(result, dict) or not isinstance(result.get("vulns", []), list):
            raise PythonDependencyAuditError("OSV querybatch result is invalid")
        resolved = []
        for entry in result.get("vulns", []):
            if not isinstance(entry, dict):
                raise PythonDependencyAuditError("OSV vulnerability entry must be an object")
            identity = entry.get("id")
            if not isinstance(identity, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,255}", identity):
                raise PythonDependencyAuditError("OSV vulnerability id is invalid")
            if "affected" in entry:
                resolved.append(entry)
                continue
            if identity not in details:
                request = urllib_request.Request(
                    OSV_VULNERABILITY_URL + identity, headers={"Accept": "application/json"}
                )
                with urllib_request.urlopen(request, timeout=PIP_AUDIT_REQUEST_TIMEOUT_SEC) as response:
                    record = json.loads(response.read())
                if not isinstance(record, dict) or record.get("id") != identity:
                    raise PythonDependencyAuditError("OSV vulnerability detail identity does not match")
                details[identity] = record
            resolved.append(details[identity])
        result["vulns"] = resolved
    return raw_response


def _run_osv_querybatch_fallback(expected_pins: dict[str, str]) -> dict[str, Any]:
    ordered_pins = sorted(expected_pins.items(), key=lambda item: item[0].casefold())
    payload = json.dumps(
        {
            "queries": [
                {"package": {"name": name, "ecosystem": "PyPI"}, "version": version} for name, version in ordered_pins
            ]
        }
    ).encode("utf-8")
    last_error: OSError | TimeoutError | UnicodeError | json.JSONDecodeError | None = None
    for _attempt in range(PIP_AUDIT_MAX_ATTEMPTS):
        request = urllib_request.Request(
            OSV_QUERYBATCH_URL, data=payload, headers={"Content-Type": "application/json", "Accept": "application/json"}
        )
        try:
            with urllib_request.urlopen(request, timeout=PIP_AUDIT_REQUEST_TIMEOUT_SEC) as response:
                raw_response = json.loads(response.read())
            raw_response = _resolve_osv_vulnerability_details(raw_response)
        except (OSError, TimeoutError, UnicodeError, json.JSONDecodeError) as exc:
            last_error = exc
            continue
        return _parse_osv_querybatch_report(raw_response, expected_pins=expected_pins)
    assert last_error is not None
    raise PythonDependencyAuditError(
        f"OSV querybatch fallback failed after {PIP_AUDIT_MAX_ATTEMPTS} attempts: {last_error}"
    ) from last_error


def _run_pip_audit(constraints_path: Path, *, python_executable: str, expected_pins: dict[str, str]) -> dict[str, Any]:
    command = [
        python_executable,
        "-m",
        "pip_audit",
        "--requirement",
        str(constraints_path),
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
        str(PIP_AUDIT_REQUEST_TIMEOUT_SEC),
    ]

    last_error: _PipAuditUnavailableError | None = None
    for _attempt in range(PIP_AUDIT_MAX_ATTEMPTS):
        try:
            completed = subprocess.run(
                command, cwd=ROOT, capture_output=True, check=False, encoding="utf-8", errors="replace", timeout=300
            )
        except subprocess.TimeoutExpired as exc:
            raise PythonDependencyAuditError("pip-audit timed out after 300 seconds") from exc
        except OSError as exc:
            raise PythonDependencyAuditError(f"could not start pip-audit: {exc}") from exc
        try:
            raw_report = json.loads(completed.stdout)
        except json.JSONDecodeError:
            detail = completed.stderr.strip() or completed.stdout.strip() or "no output"
            last_error = _PipAuditUnavailableError(f"pip-audit returned invalid JSON: {detail}")
            continue
        report = parse_pip_audit_report(raw_report, expected_pins=expected_pins)
        expected_returncode = 1 if report["vulnerability_count"] else 0
        if completed.returncode != expected_returncode:
            detail = completed.stderr.strip() or f"exit code {completed.returncode}"
            raise PythonDependencyAuditError(f"unexpected pip-audit status: {detail}")
        return report

    assert last_error is not None
    raise _PipAuditUnavailableError(
        f"pip-audit did not provide complete JSON after {PIP_AUDIT_MAX_ATTEMPTS} attempts: {last_error}"
    ) from last_error


def audit_python_dependencies(
    constraints_path: Path = DEFAULT_CONSTRAINTS,
    policy_path: Path = DEFAULT_POLICY,
    *,
    python_executable: str | None = None,
) -> dict[str, Any]:
    constraints = Path(constraints_path).resolve()
    pins, constraint_violations = parse_exact_pins(constraints)
    if constraint_violations:
        raise PythonDependencyAuditError(f"constraints are not exact and unique: {constraint_violations}")
    if not pins:
        raise PythonDependencyAuditError("constraints contain no dependency pins")
    policy = load_zero_vulnerability_policy(Path(policy_path))
    try:
        report = _run_pip_audit(constraints, python_executable=python_executable or sys.executable, expected_pins=pins)
        audit_backend = "pip-audit"
    except _PipAuditUnavailableError as pip_audit_error:
        try:
            report = _run_osv_querybatch_fallback(pins)
        except PythonDependencyAuditError as fallback_error:
            raise PythonDependencyAuditError(
                f"{pip_audit_error}; OSV querybatch fallback failed: {fallback_error}"
            ) from fallback_error
        audit_backend = "osv-querybatch-fallback"
    violations: list[dict[str, int | str]] = []
    if report["vulnerability_count"] > policy["maximum_vulnerabilities"]:
        violations.append(
            {
                "kind": "vulnerability_budget_exceeded",
                "actual": report["vulnerability_count"],
                "maximum": policy["maximum_vulnerabilities"],
            }
        )
    return {
        "schema_version": 1,
        "ok": not violations,
        "constraints_path": str(constraints),
        "policy_path": str(Path(policy_path).resolve()),
        "vulnerability_service": "osv",
        "audit_backend": audit_backend,
        "report": report,
        "violations": violations,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit the exact Python CI dependency closure against a zero-vulnerability policy."
    )
    parser.add_argument("--constraints", type=Path, default=DEFAULT_CONSTRAINTS)
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    parser.add_argument("--python", dest="python_executable", default=None)
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args(argv)

    try:
        payload = audit_python_dependencies(args.constraints, args.policy, python_executable=args.python_executable)
    except PythonDependencyAuditError as exc:
        print(f"[ERROR] Python dependency audit: {exc}")
        return 2
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True), encoding="utf-8")
    report = payload["report"]
    print(
        "[python] "
        f"dependencies={report['dependency_count']} "
        f"vulnerable_packages={report['vulnerable_package_count']} "
        f"vulnerabilities={report['vulnerability_count']}"
    )
    if payload["ok"]:
        print("[OK] Python dependency audit policy satisfied")
        return 0
    for violation in payload["violations"]:
        print(f"[FAIL] vulnerabilities: actual={violation['actual']} maximum={violation['maximum']}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
