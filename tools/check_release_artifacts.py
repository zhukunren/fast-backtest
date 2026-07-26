from __future__ import annotations

import argparse
import glob
import stat
import tarfile
import zipfile
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

try:
    from release_artifact_metadata import (
        EXPECTED_DIST_INFO_ROOT,
        EXPECTED_SDIST_ROOT,
        check_artifact_filename,
        check_wheel_metadata,
        check_wheel_record,
    )
except ModuleNotFoundError:
    from tools.release_artifact_metadata import (
        EXPECTED_DIST_INFO_ROOT,
        EXPECTED_SDIST_ROOT,
        check_artifact_filename,
        check_wheel_metadata,
        check_wheel_record,
    )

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
    "docs/public/package_readme.md",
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
ALLOWED_SDIST_INTERNAL_MEMBERS = {"docs/public/package_readme.md"}

ALLOWED_SDIST_BUILD_MEMBERS = {
    "PKG-INFO",
    "setup.cfg",
    "examples/sample_data/README.md",
    "src/jshs.egg-info/PKG-INFO",
    "src/jshs.egg-info/SOURCES.txt",
    "src/jshs.egg-info/dependency_links.txt",
    "src/jshs.egg-info/entry_points.txt",
    "src/jshs.egg-info/requires.txt",
    "src/jshs.egg-info/top_level.txt",
}

ALLOWED_WHEEL_METADATA_SUFFIXES = {
    "METADATA",
    "RECORD",
    "WHEEL",
    "entry_points.txt",
    "licenses/LICENSE",
    "top_level.txt",
}

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect built jshs wheel and sdist contents.")
    parser.add_argument(
        "paths",
        nargs="*",
        help="Artifact files, directories, or glob patterns. Defaults to dist_public.",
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
    paths = explicit_paths or ["dist_public"]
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
                failures.extend(_check_directory_artifact_set(path, discovered))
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
    failures = check_artifact_filename(path)
    if path.name.endswith(".whl"):
        failures.extend(inspect_wheel(path))
        return failures
    if path.name.endswith(".tar.gz"):
        failures.extend(inspect_sdist(path))
        return failures
    failures.append(f"unsupported artifact type: {path}")
    return failures


def inspect_wheel(path: Path) -> list[str]:
    with zipfile.ZipFile(path) as archive:
        entries = archive.infolist()
        members = [entry.filename for entry in entries]
        failures = check_wheel_members(members)
        _check_raw_archive_paths(members, "wheel", failures)
        symlinks = sorted(
            {
                entry.filename
                for entry in entries
                if stat.S_IFMT(entry.external_attr >> 16) == stat.S_IFLNK
            },
            key=str.casefold,
        )
        if symlinks:
            failures.append(f"wheel contains symbolic links: {symlinks}")
        metadata_members = [name for name in members if name.endswith(".dist-info/METADATA")]
        if len(metadata_members) == 1:
            try:
                metadata = archive.read(metadata_members[0]).decode("utf-8", errors="strict")
            except UnicodeDecodeError as exc:
                failures.append(f"wheel METADATA is not valid UTF-8: {exc}")
            else:
                failures.extend(check_wheel_metadata(metadata))
        record_members = [name for name in members if name.endswith(".dist-info/RECORD")]
        if len(record_members) == 1:
            failures.extend(check_wheel_record(archive, record_members[0]))
    return failures


def inspect_sdist(path: Path) -> list[str]:
    with tarfile.open(path, mode="r:gz") as archive:
        entries = archive.getmembers()
        failures = check_sdist_members(member.name for member in entries if member.isfile())
        _check_raw_archive_paths([member.name for member in entries], "sdist", failures)
        unsupported = sorted(
            {member.name for member in entries if not member.isfile() and not member.isdir()},
            key=str.casefold,
        )
        if unsupported:
            failures.append(f"sdist contains links or special members: {unsupported}")
        return failures


def check_wheel_members(raw_members: Iterable[str]) -> list[str]:
    members = _normalize_members(raw_members)
    member_set = set(members)
    failures: list[str] = []

    _check_duplicate_members(members, "wheel", failures)
    _check_unsafe_archive_paths(members, "wheel", failures)
    _check_internal_roots(members, failures)
    _check_missing_members(REQUIRED_WHEEL_MEMBERS, member_set, "wheel", failures)
    unexpected = sorted(
        (
            member
            for member in member_set
            if member not in REQUIRED_WHEEL_MEMBERS and not _is_allowed_wheel_metadata(member)
        ),
        key=str.casefold,
    )
    if unexpected:
        failures.append(f"wheel contains unexpected members: {unexpected}")

    metadata_members = [name for name in members if name.endswith(".dist-info/METADATA")]
    if len(metadata_members) != 1:
        failures.append(f"wheel must contain exactly one METADATA file, found {len(metadata_members)}")
    license_members = [name for name in members if name.endswith(".dist-info/licenses/LICENSE")]
    if len(license_members) != 1:
        failures.append(f"wheel must contain exactly one dist-info LICENSE file, found {len(license_members)}")
    return failures


def check_sdist_members(raw_members: Iterable[str]) -> list[str]:
    archive_members = _normalize_members(raw_members)
    failures: list[str] = []
    _check_duplicate_members(archive_members, "sdist", failures)
    _check_unsafe_archive_paths(archive_members, "sdist", failures)
    _check_sdist_root(archive_members, failures)
    members = _strip_sdist_root(archive_members)
    member_set = set(members)

    internal_candidates = [member for member in members if member not in ALLOWED_SDIST_INTERNAL_MEMBERS]
    _check_internal_roots(internal_candidates, failures)
    _check_missing_members(REQUIRED_SDIST_MEMBERS, member_set, "sdist", failures)
    allowed = REQUIRED_SDIST_MEMBERS | ALLOWED_SDIST_BUILD_MEMBERS
    unexpected = sorted(member_set - allowed, key=str.casefold)
    if unexpected:
        failures.append(f"sdist contains unexpected members: {unexpected}")
    return failures


def _is_allowed_wheel_metadata(member: str) -> bool:
    marker = ".dist-info/"
    if marker not in member:
        return False
    prefix, suffix = member.split(marker, maxsplit=1)
    expected_prefix = EXPECTED_DIST_INFO_ROOT.removesuffix(".dist-info")
    return prefix == expected_prefix and suffix in ALLOWED_WHEEL_METADATA_SUFFIXES


def _expand_raw_path(raw: str) -> list[Path]:
    if any(character in raw for character in "*?["):
        pattern = str(Path(raw)) if Path(raw).is_absolute() else str(ROOT / raw)
        return [Path(match) for match in glob.glob(pattern)]
    path = Path(raw)
    if not path.is_absolute():
        path = ROOT / path
    return [path] if path.exists() else []


def _artifacts_in_directory(directory: Path) -> list[Path]:
    artifacts = [*directory.glob("jshs-*.whl"), *directory.glob("jshs-*.tar.gz")]
    return sorted(
        (path for path in artifacts if path.is_file() and not path.is_symlink()),
        key=lambda path: str(path).casefold(),
    )


def _check_directory_artifact_set(directory: Path, artifacts: list[Path]) -> list[str]:
    wheels = [path for path in artifacts if path.name.endswith(".whl")]
    sdists = [path for path in artifacts if path.name.endswith(".tar.gz")]
    failures: list[str] = []
    if len(wheels) != 1:
        failures.append(f"directory must contain exactly one jshs wheel, found {len(wheels)}: {directory}")
    if len(sdists) != 1:
        failures.append(f"directory must contain exactly one jshs sdist, found {len(sdists)}: {directory}")
    allowed_names = {path.name for path in artifacts}
    try:
        entries = sorted(directory.iterdir(), key=lambda path: path.name.casefold())
    except OSError as exc:
        failures.append(f"could not inspect artifact directory {directory}: {type(exc).__name__}: {exc}")
        return failures
    unexpected: list[str] = []
    for entry in entries:
        if entry.is_symlink():
            unexpected.append(f"{entry.name} (symlink)")
        elif entry.is_dir():
            unexpected.append(f"{entry.name}/")
        elif not entry.is_file():
            unexpected.append(f"{entry.name} (special)")
        elif entry.name not in allowed_names:
            unexpected.append(entry.name)
    if unexpected:
        failures.append(f"artifact directory contains unexpected entries: {unexpected}")
    return failures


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


def _check_duplicate_members(members: list[str], label: str, failures: list[str]) -> None:
    duplicates = sorted(
        (member for member, count in Counter(members).items() if count > 1),
        key=str.casefold,
    )
    if duplicates:
        failures.append(f"{label} contains duplicate members: {duplicates}")


def _check_unsafe_archive_paths(members: list[str], label: str, failures: list[str]) -> None:
    unsafe = sorted(
        {
            member
            for member in members
            if member.startswith("/")
            or (len(member) >= 3 and member[1:3] == ":/")
            or any(part in {"", ".", ".."} for part in member.split("/"))
        },
        key=str.casefold,
    )
    if unsafe:
        failures.append(f"{label} contains unsafe member paths: {unsafe}")


def _check_raw_archive_paths(
    raw_members: Iterable[str],
    label: str,
    failures: list[str],
) -> None:
    members: list[str] = []
    for raw_member in raw_members:
        member = str(raw_member).replace("\\", "/").strip().rstrip("/")
        while member.startswith("./"):
            member = member[2:]
        if member:
            members.append(member)
    _check_unsafe_archive_paths(members, label, failures)


def _check_sdist_root(members: list[str], failures: list[str]) -> None:
    expected_prefix = f"{EXPECTED_SDIST_ROOT}/"
    invalid = sorted(
        {member for member in members if not member.startswith(expected_prefix)},
        key=str.casefold,
    )
    if invalid:
        failures.append(
            f"sdist members must use root {EXPECTED_SDIST_ROOT!r}: {invalid}"
        )


def _strip_sdist_root(members: list[str]) -> list[str]:
    if any("/" not in member for member in members):
        return members
    first_parts = {member.split("/", 1)[0] for member in members}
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


if __name__ == "__main__":
    raise SystemExit(main())
