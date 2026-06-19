from __future__ import annotations

import argparse
import glob
import tarfile
import zipfile
from collections.abc import Iterable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

INTERNAL_ROOTS = {
    "app",
    "backtest",
    "config",
    "core",
    "data",
    "docs",
    "integrations",
    "output",
    "projects",
    "runtime_lifecycle",
    "strategies",
    "strategy_library",
    "tests",
    "tests_support",
    "tools",
    "trading",
    "web",
}

REQUIRED_WHEEL_MEMBERS = {
    "jshs/__init__.py",
    "jshs/backtest.py",
    "jshs/broker.py",
    "jshs/data.py",
    "jshs/doctor.py",
    "jshs/errors.py",
    "jshs/result.py",
    "jshs/strategy.py",
    "jshs/py.typed",
}

REQUIRED_SDIST_MEMBERS = {
    "LICENSE",
    "MANIFEST.in",
    "README.md",
    "pyproject.toml",
    "examples/quickstart.py",
    "examples/custom_strategy.py",
    "examples/cross_sectional_rank.py",
    "examples/sample_data/prices.csv",
    "examples/sample_data/universe.csv",
    "src/jshs/__init__.py",
    "src/jshs/backtest.py",
    "src/jshs/broker.py",
    "src/jshs/data.py",
    "src/jshs/doctor.py",
    "src/jshs/errors.py",
    "src/jshs/result.py",
    "src/jshs/strategy.py",
    "src/jshs/py.typed",
}

BASE_DEPENDENCY_DENYLIST = {
    "flask",
    "flask-cors",
    "matplotlib",
    "plotly",
    "pymysql",
    "sqlalchemy",
    "tushare",
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect built jshs wheel and sdist contents.")
    parser.add_argument(
        "paths",
        nargs="*",
        help="Artifact files, directories, or glob patterns. Defaults to dist_public and dist.",
    )
    parser.add_argument("--quiet", action="store_true", help="Only print failures.")
    args = parser.parse_args(argv)

    artifacts, resolve_failures = resolve_artifacts(args.paths)
    failures = list(resolve_failures)
    for artifact in artifacts:
        artifact_failures = inspect_artifact(artifact)
        failures.extend(f"{artifact.name}: {failure}" for failure in artifact_failures)

    if failures:
        for failure in failures:
            print(f"[FAIL] {failure}")
        return 1
    if not args.quiet:
        for artifact in artifacts:
            print(f"[OK] release artifact: {artifact}")
    return 0


def resolve_artifacts(raw_paths: Iterable[str]) -> tuple[list[Path], list[str]]:
    explicit_paths = list(raw_paths)
    default_scan = not explicit_paths
    paths = explicit_paths or ["dist_public", "dist"]
    artifacts: list[Path] = []
    failures: list[str] = []

    for raw in paths:
        matches = _expand_raw_path(raw)
        if not matches:
            if not default_scan:
                failures.append(f"artifact path did not match anything: {raw}")
            continue
        for path in matches:
            if path.is_dir():
                discovered = _artifacts_in_directory(path)
                if not discovered and not default_scan:
                    failures.append(f"directory contains no jshs artifacts: {path}")
                artifacts.extend(discovered)
            elif _is_supported_artifact(path):
                artifacts.append(path)
            else:
                failures.append(f"unsupported artifact type: {path}")

    artifacts = _dedupe_sorted(artifacts)
    if not artifacts:
        failures.append("no release artifacts found")
    return artifacts, failures


def inspect_artifact(path: Path) -> list[str]:
    if path.name.endswith(".whl"):
        return inspect_wheel(path)
    if path.name.endswith(".tar.gz"):
        return inspect_sdist(path)
    return [f"unsupported artifact type: {path}"]


def inspect_wheel(path: Path) -> list[str]:
    with zipfile.ZipFile(path) as archive:
        members = archive.namelist()
        failures = check_wheel_members(members)
        metadata_members = [name for name in members if name.endswith(".dist-info/METADATA")]
        if len(metadata_members) == 1:
            metadata = archive.read(metadata_members[0]).decode("utf-8", errors="replace")
            failures.extend(check_wheel_metadata(metadata))
    return failures


def inspect_sdist(path: Path) -> list[str]:
    with tarfile.open(path, mode="r:gz") as archive:
        return check_sdist_members(member.name for member in archive.getmembers())


def check_wheel_members(raw_members: Iterable[str]) -> list[str]:
    members = _normalize_members(raw_members)
    member_set = set(members)
    failures: list[str] = []

    _check_internal_roots(members, failures)
    _check_missing_members(REQUIRED_WHEEL_MEMBERS, member_set, "wheel", failures)

    metadata_members = [name for name in members if name.endswith(".dist-info/METADATA")]
    if len(metadata_members) != 1:
        failures.append(f"wheel must contain exactly one METADATA file, found {len(metadata_members)}")
    license_members = [name for name in members if name.endswith(".dist-info/licenses/LICENSE")]
    if len(license_members) != 1:
        failures.append(f"wheel must contain exactly one dist-info LICENSE file, found {len(license_members)}")
    return failures


def check_sdist_members(raw_members: Iterable[str]) -> list[str]:
    members = _strip_sdist_root(_normalize_members(raw_members))
    member_set = set(members)
    failures: list[str] = []

    _check_internal_roots(members, failures)
    _check_missing_members(REQUIRED_SDIST_MEMBERS, member_set, "sdist", failures)
    return failures


def check_wheel_metadata(metadata: str) -> list[str]:
    failures: list[str] = []
    requires_dist = [line.partition(":")[2].strip() for line in metadata.splitlines() if line.startswith("Requires-Dist:")]
    base_dependencies = [_dependency_name(spec) for spec in requires_dist if ";" not in spec]
    leaked = sorted({name for name in base_dependencies if name in BASE_DEPENDENCY_DENYLIST})
    if leaked:
        failures.append(f"wheel base metadata includes optional dependencies: {leaked}")
    return failures


def _expand_raw_path(raw: str) -> list[Path]:
    if any(character in raw for character in "*?["):
        pattern = str(Path(raw)) if Path(raw).is_absolute() else str(ROOT / raw)
        return [Path(match) for match in glob.glob(pattern)]
    path = Path(raw)
    if not path.is_absolute():
        path = ROOT / path
    return [path] if path.exists() else []


def _artifacts_in_directory(directory: Path) -> list[Path]:
    return _dedupe_sorted([*directory.glob("jshs-*.whl"), *directory.glob("jshs-*.tar.gz")])


def _dedupe_sorted(paths: Iterable[Path]) -> list[Path]:
    deduped = {path.resolve(): path.resolve() for path in paths}
    return sorted(deduped.values(), key=lambda path: str(path).casefold())


def _is_supported_artifact(path: Path) -> bool:
    return path.name.endswith(".whl") or path.name.endswith(".tar.gz")


def _normalize_members(raw_members: Iterable[str]) -> list[str]:
    members: list[str] = []
    for raw_member in raw_members:
        member = str(raw_member).replace("\\", "/").strip()
        if not member or member.endswith("/"):
            continue
        while member.startswith("./"):
            member = member[2:]
        members.append(member)
    return sorted(members, key=str.casefold)


def _strip_sdist_root(members: list[str]) -> list[str]:
    first_parts = {member.split("/", 1)[0] for member in members if "/" in member}
    if len(first_parts) != 1:
        return members
    root = next(iter(first_parts))
    prefix = f"{root}/"
    return sorted(
        [member.removeprefix(prefix) for member in members if member.startswith(prefix)],
        key=str.casefold,
    )


def _check_internal_roots(members: list[str], failures: list[str]) -> None:
    leaked_roots = sorted({member.split("/", 1)[0] for member in members} & INTERNAL_ROOTS)
    if leaked_roots:
        failures.append(f"artifact contains internal roots: {leaked_roots}")


def _check_missing_members(required: set[str], actual: set[str], label: str, failures: list[str]) -> None:
    missing = sorted(required - actual, key=str.casefold)
    if missing:
        failures.append(f"{label} is missing required members: {missing}")


def _dependency_name(requirement: str) -> str:
    requirement = requirement.strip().lower()
    for separator in ("<", ">", "=", "!", "~", "[", " "):
        requirement = requirement.split(separator, 1)[0]
    return requirement


if __name__ == "__main__":
    raise SystemExit(main())
