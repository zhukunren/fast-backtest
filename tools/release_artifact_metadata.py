from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import tomllib
import zipfile
from collections import Counter
from email import policy
from email.parser import Parser
from pathlib import Path

from packaging.markers import Marker
from packaging.requirements import InvalidRequirement, Requirement
from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.utils import canonicalize_name, parse_sdist_filename, parse_wheel_filename
from packaging.version import InvalidVersion, Version

ROOT = Path(__file__).resolve().parents[1]

BASE_DEPENDENCY_DENYLIST = {
    "flask",
    "flask-cors",
    "matplotlib",
    "plotly",
    "pymysql",
    "sqlalchemy",
    "tushare",
}


def _project_metadata() -> tuple[str, str, str, tuple[str, ...], dict[str, tuple[str, ...]]]:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = data["project"]
    optional = {
        str(extra): tuple(str(value) for value in values)
        for extra, values in project.get("optional-dependencies", {}).items()
    }
    return (
        str(project["name"]),
        str(project["version"]),
        str(project["requires-python"]),
        tuple(str(value) for value in project.get("dependencies", ())),
        optional,
    )


(
    PROJECT_NAME,
    PROJECT_VERSION,
    PROJECT_REQUIRES_PYTHON,
    PROJECT_DEPENDENCIES,
    PROJECT_OPTIONAL_DEPENDENCIES,
) = _project_metadata()
NORMALIZED_PROJECT_NAME = canonicalize_name(PROJECT_NAME)
EXPECTED_SDIST_ROOT = f"{PROJECT_NAME}-{PROJECT_VERSION}"
EXPECTED_DIST_INFO_ROOT = (
    f"{NORMALIZED_PROJECT_NAME.replace('-', '_')}-{Version(PROJECT_VERSION)}.dist-info"
)

RequirementSignature = tuple[str, tuple[str, ...], str, str]


def check_artifact_filename(path: Path) -> list[str]:
    try:
        if path.name.endswith(".whl"):
            distribution, version, _build, _tags = parse_wheel_filename(path.name)
        elif path.name.endswith(".tar.gz"):
            distribution, version = parse_sdist_filename(path.name)
        else:
            return []
    except (InvalidVersion, ValueError) as exc:
        return [f"invalid artifact filename: {path.name}: {exc}"]

    failures: list[str] = []
    if canonicalize_name(str(distribution)) != NORMALIZED_PROJECT_NAME:
        failures.append(
            f"artifact distribution {str(distribution)!r} does not match {PROJECT_NAME!r}"
        )
    if version != Version(PROJECT_VERSION):
        failures.append(
            f"artifact version {str(version)!r} does not match {PROJECT_VERSION!r}"
        )
    return failures


def _signature(requirement: Requirement, *, marker: Marker | None = None) -> RequirementSignature:
    effective_marker = marker if marker is not None else requirement.marker
    return (
        canonicalize_name(requirement.name),
        tuple(sorted(requirement.extras, key=str.casefold)),
        str(requirement.specifier),
        str(effective_marker) if effective_marker is not None else "",
    )


def _expected_requirements() -> Counter[RequirementSignature]:
    expected: Counter[RequirementSignature] = Counter()
    for raw in PROJECT_DEPENDENCIES:
        requirement = Requirement(raw)
        expected[_signature(requirement)] += 1
    for extra, values in PROJECT_OPTIONAL_DEPENDENCIES.items():
        for raw in values:
            requirement = Requirement(raw)
            extra_clause = f"extra == {json.dumps(extra)}"
            marker_text = (
                f"({requirement.marker}) and {extra_clause}"
                if requirement.marker is not None
                else extra_clause
            )
            expected[_signature(requirement, marker=Marker(marker_text))] += 1
    return expected


def _format_signatures(signatures: Counter[RequirementSignature]) -> list[str]:
    values: list[str] = []
    for signature, count in signatures.items():
        name, extras, specifier, marker = signature
        extra_text = f"[{','.join(extras)}]" if extras else ""
        value = f"{name}{extra_text}{specifier}"
        if marker:
            value += f"; {marker}"
        values.extend([value] * count)
    return sorted(values, key=str.casefold)


def check_wheel_metadata(metadata: str) -> list[str]:
    message = Parser(policy=policy.default).parsestr(metadata)
    failures: list[str] = []

    names = [str(value) for value in message.get_all("Name", [])]
    if len(names) != 1 or canonicalize_name(names[0]) != NORMALIZED_PROJECT_NAME:
        failures.append(f"wheel METADATA Name must be exactly {PROJECT_NAME!r}, got {names!r}")

    versions = [str(value) for value in message.get_all("Version", [])]
    try:
        version_matches = len(versions) == 1 and Version(versions[0]) == Version(PROJECT_VERSION)
    except InvalidVersion:
        version_matches = False
    if not version_matches:
        failures.append(
            f"wheel METADATA Version must be exactly {PROJECT_VERSION!r}, got {versions!r}"
        )

    requires_python = [str(value) for value in message.get_all("Requires-Python", [])]
    try:
        python_matches = (
            len(requires_python) == 1
            and SpecifierSet(requires_python[0]) == SpecifierSet(PROJECT_REQUIRES_PYTHON)
        )
    except InvalidSpecifier:
        python_matches = False
    if not python_matches:
        failures.append(
            "wheel METADATA Requires-Python does not match pyproject: "
            f"expected {PROJECT_REQUIRES_PYTHON!r}, got {requires_python!r}"
        )

    actual_requirements: Counter[RequirementSignature] = Counter()
    parsed_requirements: list[Requirement] = []
    for raw in (str(value) for value in message.get_all("Requires-Dist", [])):
        try:
            requirement = Requirement(raw)
        except InvalidRequirement as exc:
            failures.append(f"wheel METADATA has invalid Requires-Dist {raw!r}: {exc}")
            continue
        parsed_requirements.append(requirement)
        actual_requirements[_signature(requirement)] += 1

    expected_requirements = _expected_requirements()
    if actual_requirements != expected_requirements:
        failures.append(
            "wheel METADATA dependency contract mismatch: "
            f"missing={_format_signatures(expected_requirements - actual_requirements)} "
            f"unexpected={_format_signatures(actual_requirements - expected_requirements)}"
        )

    leaked = sorted(
        {
            canonicalize_name(requirement.name)
            for requirement in parsed_requirements
            if canonicalize_name(requirement.name) in BASE_DEPENDENCY_DENYLIST
            and (requirement.marker is None or "extra" not in str(requirement.marker))
        },
        key=str.casefold,
    )
    if leaked:
        failures.append(f"wheel base metadata includes optional dependencies: {leaked}")

    expected_extras = {canonicalize_name(value) for value in PROJECT_OPTIONAL_DEPENDENCIES}
    actual_extras = {
        canonicalize_name(str(value)) for value in message.get_all("Provides-Extra", [])
    }
    if actual_extras != expected_extras:
        failures.append(
            "wheel METADATA Provides-Extra mismatch: "
            f"expected={sorted(expected_extras)} actual={sorted(actual_extras)}"
        )
    return failures


def check_wheel_record(archive: zipfile.ZipFile, record_member: str) -> list[str]:
    failures: list[str] = []
    try:
        record_text = archive.read(record_member).decode("utf-8", errors="strict")
    except (KeyError, UnicodeDecodeError) as exc:
        return [f"wheel RECORD cannot be read as UTF-8: {exc}"]

    rows = list(csv.reader(io.StringIO(record_text, newline="")))
    if any(len(row) != 3 for row in rows):
        return ["wheel RECORD rows must each contain exactly three fields"]
    paths = [row[0] for row in rows]
    duplicates = sorted(
        (path for path, count in Counter(paths).items() if count > 1),
        key=str.casefold,
    )
    if duplicates:
        failures.append(f"wheel RECORD contains duplicate paths: {duplicates}")

    expected_paths = {entry.filename for entry in archive.infolist() if not entry.is_dir()}
    observed_paths = set(paths)
    if observed_paths != expected_paths:
        failures.append(
            "wheel RECORD member set mismatch: "
            f"missing={sorted(expected_paths - observed_paths, key=str.casefold)} "
            f"unexpected={sorted(observed_paths - expected_paths, key=str.casefold)}"
        )

    for member, encoded_hash, raw_size in rows:
        if member == record_member:
            if encoded_hash or raw_size:
                failures.append("wheel RECORD must leave its own hash and size empty")
            continue
        if member not in expected_paths:
            continue
        content = archive.read(member)
        expected_hash = base64.urlsafe_b64encode(hashlib.sha256(content).digest()).rstrip(b"=").decode("ascii")
        if encoded_hash != f"sha256={expected_hash}":
            failures.append(f"wheel RECORD hash mismatch: {member}")
        if raw_size != str(len(content)):
            failures.append(f"wheel RECORD size mismatch: {member}")
    return failures


__all__ = [
    "BASE_DEPENDENCY_DENYLIST",
    "EXPECTED_DIST_INFO_ROOT",
    "EXPECTED_SDIST_ROOT",
    "check_artifact_filename",
    "check_wheel_metadata",
    "check_wheel_record",
]
