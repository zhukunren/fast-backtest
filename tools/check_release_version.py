from __future__ import annotations

import argparse
import ast
import os
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT = ROOT / "pyproject.toml"
PACKAGE_INIT = ROOT / "src" / "jshs" / "__init__.py"
CHANGELOG = ROOT / "CHANGELOG.md"
VERSION_PATTERN = re.compile(r"^\d+\.\d+\.\d+(?:(?:a|b|rc)\d+)?(?:\.post\d+)?(?:\.dev\d+)?$")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check public release version consistency.")
    parser.add_argument("--tag", help="Optional release tag to compare, for example v0.1.0a0.")
    parser.add_argument(
        "--tag-from-env",
        action="store_true",
        help="Compare GITHUB_REF_NAME when GITHUB_REF_TYPE is tag.",
    )
    parser.add_argument("--quiet", action="store_true", help="Only print failures.")
    args = parser.parse_args(argv)

    tag = args.tag
    if args.tag_from_env and os.environ.get("GITHUB_REF_TYPE") == "tag":
        tag = os.environ.get("GITHUB_REF_NAME")

    failures = check_release_version(tag=tag)
    if failures:
        for failure in failures:
            print(f"[FAIL] {failure}")
        return 1
    if not args.quiet:
        print(f"[OK] release version: {read_pyproject_version()}")
    return 0


def check_release_version(*, tag: str | None = None) -> list[str]:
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
    return failures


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
