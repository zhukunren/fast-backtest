from __future__ import annotations

import argparse
import re
from collections.abc import Iterable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAX_PUBLIC_FILE_BYTES = 2_000_000

PUBLIC_ROOTS = (
    "examples",
    "src/jshs",
)

PUBLIC_FILES = (
    ".github/dependabot.yml",
    ".github/ISSUE_TEMPLATE/bug_report.yml",
    ".github/ISSUE_TEMPLATE/feature_request.yml",
    ".github/pull_request_template.md",
    ".github/workflows/public-ci.yml",
    ".github/workflows/release-artifacts.yml",
    ".gitignore",
    "CHANGELOG.md",
    "CODE_OF_CONDUCT.md",
    "CONTRIBUTING.md",
    "LICENSE",
    "MANIFEST.in",
    "README.md",
    "ROADMAP.md",
    "SECURITY.md",
    "constraints-ci.txt",
    "python-dependency-audit-policy.json",
    "pyproject.toml",
    "tests/test_public_documentation_contracts.py",
    "tests/test_public_benchmark_tool.py",
    "tests/test_public_contracts.py",
    "tests/test_public_api.py",
    "tests/test_public_release_surface.py",
    "docs/public/README.md",
    "docs/public/package_readme.md",
    "docs/public/quickstart.md",
    "docs/public/strategy_guide.md",
    "docs/public/data_guide.md",
    "docs/public/data_licensing.md",
    "docs/public/api_reference.md",
    "docs/public/limitations.md",
    "tools/audit_ci_constraints.py",
    "tools/audit_python_dependencies.py",
    "tools/audit_open_source.py",
    "tools/audit_public_hygiene.py",
    "tools/audit_sample_data.py",
    "tools/benchmark_public_api.py",
    "tools/check_release_version.py",
    "tools/check_release_artifacts.py",
    "tools/release_artifact_metadata.py",
    "tools/export_public_repo.py",
    "tools/smoke_installed_wheel.py",
    "tools/smoke_public_snapshot.py",
    "tools/smoke_remote_install.py",
)

TEXT_SUFFIXES = {
    "",
    ".csv",
    ".in",
    ".md",
    ".py",
    ".toml",
    ".txt",
    ".yml",
    ".yaml",
}

SECRET_PATTERNS = (
    ("private key block", re.compile(r"-----BEGIN (?:RSA |DSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("aws access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github token", re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{30,}\b")),
    (
        "generic secret assignment",
        re.compile(
            r"(?i)\b(?:api[_-]?key|access[_-]?token|secret|token|password|passwd|pwd)\b"
            r"\s*[:=]\s*['\"]?"
            r"(?!<|\$|%|\.\.\.|changeme|example|your[_-]|xxx|none|null)"
            r"[A-Za-z0-9][A-Za-z0-9_./+=:@-]{11,}"
        ),
    ),
)

REPOSITORY_ABSOLUTE_PATH = str(ROOT.resolve())

PRIVATE_PATH_PATTERNS = (
    ("repository absolute path", re.compile(re.escape(REPOSITORY_ABSOLUTE_PATH))),
    ("windows user path", re.compile(r"\b[A-Z]:\\Users\\[^\\\s]+")),
    ("unix home path", re.compile(r"\b/(?:Users|home)/[A-Za-z0-9._-]+")),
)

CONNECTION_PATTERNS = (
    (
        "database url with credentials",
        re.compile(r"(?i)\b(?:mysql|mariadb|postgres|postgresql)://[^:\s/@]+:[^@\s]+@"),
    ),
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit public candidate files for release hygiene issues.")
    parser.add_argument("--quiet", action="store_true", help="Only print failures.")
    args = parser.parse_args(argv)

    files = collect_public_files()
    failures: list[str] = []
    for path in files:
        failures.extend(check_public_file(path))

    if failures:
        for failure in failures:
            print(f"[FAIL] {failure}")
        return 1
    if not args.quiet:
        print(f"[OK] public hygiene: {len(files)} files")
    return 0


def collect_public_files() -> list[Path]:
    files: set[Path] = set()
    for relative in PUBLIC_FILES:
        path = ROOT / relative
        if path.is_file():
            files.add(path)
    for relative in PUBLIC_ROOTS:
        root = ROOT / relative
        if root.exists():
            files.update(path for path in root.rglob("*") if _is_candidate_file(path))
    return sorted(files, key=lambda path: str(path.relative_to(ROOT)).casefold())


def check_public_file(path: Path) -> list[str]:
    failures: list[str] = []
    relative = path.relative_to(ROOT)
    size = path.stat().st_size
    if size > MAX_PUBLIC_FILE_BYTES:
        failures.append(f"{relative}: public file is too large ({size} bytes)")
    if not _is_text_file(path):
        return failures

    text = path.read_text(encoding="utf-8", errors="replace")
    failures.extend(check_text(text, str(relative)))
    return failures


def check_text(text: str, label: str) -> list[str]:
    failures: list[str] = []
    for pattern_label, pattern in (*SECRET_PATTERNS, *PRIVATE_PATH_PATTERNS, *CONNECTION_PATTERNS):
        for line_no, line in _matching_lines(text, pattern):
            failures.append(f"{label}:{line_no}: possible {pattern_label}")
    return failures


def _matching_lines(text: str, pattern: re.Pattern[str]) -> Iterable[tuple[int, str]]:
    for line_no, line in enumerate(text.splitlines(), start=1):
        if pattern.search(line) or pattern.search(line.replace("\\\\", "\\")):
            yield line_no, line


def _is_candidate_file(path: Path) -> bool:
    return path.is_file() and "__pycache__" not in path.parts and path.suffix.lower() in TEXT_SUFFIXES


def _is_text_file(path: Path) -> bool:
    return path.suffix.lower() in TEXT_SUFFIXES


if __name__ == "__main__":
    raise SystemExit(main())
