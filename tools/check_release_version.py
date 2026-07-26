from __future__ import annotations

import argparse
import ast
import os
import re
import subprocess
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT = ROOT / "pyproject.toml"
PACKAGE_INIT = ROOT / "src" / "jshs" / "__init__.py"
CHANGELOG = ROOT / "CHANGELOG.md"
VERSION_PATTERN = re.compile(r"^\d+\.\d+\.\d+(?:(?:a|b|rc)\d+)?(?:\.post\d+)?(?:\.dev\d+)?$")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check public release version consistency.")
    parser.add_argument("--tag", help="Optional release tag to compare, for example v0.1.0a1.")
    parser.add_argument(
        "--tag-from-env",
        action="store_true",
        help="Compare GITHUB_REF_NAME when GITHUB_REF_TYPE is tag.",
    )
    parser.add_argument(
        "--require-tag-env",
        action="store_true",
        help="Fail unless GITHUB_REF_TYPE is tag. Use for release artifact workflows.",
    )
    parser.add_argument("--quiet", action="store_true", help="Only print failures.")
    args = parser.parse_args(argv)

    tag = args.tag
    environment_failures: list[str] = []
    if args.tag_from_env and os.environ.get("GITHUB_REF_TYPE") == "tag":
        environment_tag = os.environ.get("GITHUB_REF_NAME")
        if not environment_tag:
            environment_failures.append("GITHUB_REF_NAME is required when GITHUB_REF_TYPE is tag")
        else:
            if tag is not None and tag != environment_tag:
                environment_failures.append(
                    f"explicit release tag {tag!r} does not match environment tag {environment_tag!r}"
                )
            tag = environment_tag
    elif args.require_tag_env:
        environment_failures.append("GITHUB_REF_TYPE must be 'tag' for release artifacts")

    failures = [*environment_failures, *check_release_version(tag=tag)]
    if failures:
        for failure in failures:
            print(f"[FAIL] {failure}")
        return 1
    if not args.quiet:
        print(f"[OK] release version: {read_pyproject_version()}")
    return 0


def check_release_version(*, tag: str | None = None, repo_root: Path = ROOT) -> list[str]:
    failures: list[str] = []
    pyproject_version = read_pyproject_version()
    package_version = read_package_version()

    if not VERSION_PATTERN.match(pyproject_version):
        failures.append(f"pyproject version is not an expected public version: {pyproject_version}")
    if package_version != pyproject_version:
        failures.append(f"package __version__ {package_version!r} does not match pyproject {pyproject_version!r}")
    changelog_text = CHANGELOG.read_text(encoding="utf-8")
    if f"## [{pyproject_version}]" not in changelog_text:
        failures.append(f"CHANGELOG.md missing section for version {pyproject_version}")
    if tag:
        expected = f"v{pyproject_version}"
        if tag != expected:
            failures.append(f"release tag {tag!r} does not match expected {expected!r}")
    failures.extend(check_version_tag_collision(pyproject_version, repo_root=repo_root))
    return failures


def check_version_tag_collision(version: str, *, repo_root: Path = ROOT) -> list[str]:
    """Reject an existing version tag that does not peel to the candidate HEAD."""
    if not (repo_root / ".git").exists():
        return []

    tag = f"v{version}"
    tag_ref = f"refs/tags/{tag}"
    try:
        presence = _run_git(repo_root, "show-ref", "--verify", "--quiet", tag_ref)
    except OSError as exc:
        return [f"could not inspect release tag {tag!r}: {exc}"]

    if presence.returncode == 1:
        return []
    if presence.returncode != 0:
        return [f"could not inspect release tag {tag!r}: {_git_error(presence)}"]

    try:
        tag_commit = _run_git(repo_root, "rev-parse", "--verify", f"{tag_ref}^{{commit}}")
    except OSError as exc:
        return [f"could not resolve release tag {tag!r}: {exc}"]
    if tag_commit.returncode != 0:
        return [f"release tag {tag!r} exists but does not resolve to a commit: {_git_error(tag_commit)}"]

    try:
        head_commit = _run_git(repo_root, "rev-parse", "--verify", "HEAD^{commit}")
    except OSError as exc:
        return [f"could not resolve candidate HEAD: {exc}"]
    if head_commit.returncode != 0:
        return [f"could not resolve candidate HEAD: {_git_error(head_commit)}"]

    peeled_tag = tag_commit.stdout.strip()
    head = head_commit.stdout.strip()
    if not peeled_tag or not head:
        return [f"could not compare release tag {tag!r} with candidate HEAD"]
    if peeled_tag != head:
        return [
            f"release tag {tag!r} already exists at {peeled_tag}, "
            f"but candidate HEAD is {head}; bump the public version"
        ]
    return []


def _run_git(repo_root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo_root), *args],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def _git_error(completed: subprocess.CompletedProcess[str]) -> str:
    return completed.stderr.strip() or completed.stdout.strip() or f"git exited {completed.returncode}"


def read_pyproject_version() -> str:
    data = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    version = data.get("project", {}).get("version")
    if not isinstance(version, str):
        raise RuntimeError("pyproject.toml project.version must be a string")
    return version


def read_package_version() -> str:
    tree = ast.parse(PACKAGE_INIT.read_text(encoding="utf-8"), filename=str(PACKAGE_INIT))
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "__version__":
                    value = ast.literal_eval(node.value)
                    if isinstance(value, str):
                        return value
    raise RuntimeError("src/jshs/__init__.py must assign string __version__")


if __name__ == "__main__":
    raise SystemExit(main())
