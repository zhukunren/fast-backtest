from __future__ import annotations

import argparse
import shutil
from pathlib import Path

try:
    from audit_public_hygiene import PUBLIC_FILES, PUBLIC_ROOTS
except ModuleNotFoundError:
    from tools.audit_public_hygiene import PUBLIC_FILES, PUBLIC_ROOTS

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TARGET = ROOT / "output" / "public_repo_snapshot"
PUBLIC_DEPENDABOT_PATH = Path(".github/dependabot.yml")
PUBLIC_DEPENDABOT_CONFIG = """version: 2
updates:
  - package-ecosystem: "github-actions"
    directory: "/"
    schedule:
      interval: "weekly"
  - package-ecosystem: "pip"
    directory: "/"
    schedule:
      interval: "weekly"
"""

FORBIDDEN_TOP_LEVEL = {
    "ai",
    "app",
    "backtest",
    "config",
    "core",
    "data",
    "integrations",
    "output",
    "projects",
    "research",
    "runtime_lifecycle",
    "strategies",
    "strategy_library",
    "tests_support",
    "trading",
    "web",
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export a clean public repository snapshot.")
    parser.add_argument(
        "--target",
        type=Path,
        default=DEFAULT_TARGET,
        help="Output directory for the public snapshot. Defaults to output/public_repo_snapshot.",
    )
    parser.add_argument("--clean", action="store_true", help="Remove the existing target before exporting.")
    parser.add_argument("--quiet", action="store_true", help="Only print failures.")
    args = parser.parse_args(argv)

    target = args.target if args.target.is_absolute() else ROOT / args.target
    target = target.resolve()
    failures = export_public_repo(target=target, clean=args.clean)
    if failures:
        for failure in failures:
            print(f"[FAIL] {failure}")
        return 1
    if not args.quiet:
        print(f"[OK] public repo snapshot: {target}")
    return 0


def export_public_repo(*, target: Path, clean: bool = False) -> list[str]:
    failures: list[str] = []
    if target.exists():
        if not clean:
            return [f"target already exists: {target}"]
        if not _is_safe_clean_target(target):
            return [f"refusing to clean target outside output directory: {target}"]
        shutil.rmtree(target)
    target.mkdir(parents=True, exist_ok=True)

    for relative in _public_paths():
        source = ROOT / relative
        destination = target / relative
        if not source.exists():
            failures.append(f"missing source: {relative}")
            continue
        if relative == PUBLIC_DEPENDABOT_PATH:
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(PUBLIC_DEPENDABOT_CONFIG, encoding="utf-8", newline="\n")
        elif source.is_dir():
            shutil.copytree(source, destination, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        else:
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)

    package_readme = target / "docs" / "public" / "package_readme.md"
    if package_readme.is_file():
        shutil.copy2(package_readme, target / "README.md")
    else:
        failures.append("missing standalone public package README")

    failures.extend(check_exported_snapshot(target))
    return failures


def check_exported_snapshot(target: Path) -> list[str]:
    failures: list[str] = []
    top_level = {
        path.name
        for path in target.iterdir()
        if path.name not in {".git", ".pytest_cache"} and not path.name.endswith(".egg-info")
    }
    leaked = sorted(top_level & FORBIDDEN_TOP_LEVEL)
    if leaked:
        failures.append(f"snapshot contains forbidden top-level entries: {leaked}")
    for required in (
        "README.md",
        "LICENSE",
        ".github/dependabot.yml",
        "constraints-ci.txt",
        "python-dependency-audit-policy.json",
        "pyproject.toml",
        "src/jshs/__init__.py",
        "examples/quickstart.py",
        "tools/audit_ci_constraints.py",
        "tools/audit_python_dependencies.py",
        "tools/release_artifact_metadata.py",
    ):
        if not (target / required).is_file():
            failures.append(f"snapshot missing required file: {required}")
    dependabot_path = target / PUBLIC_DEPENDABOT_PATH
    if dependabot_path.is_file() and dependabot_path.read_text(encoding="utf-8") != PUBLIC_DEPENDABOT_CONFIG:
        failures.append("snapshot Dependabot configuration does not match the public dependency surface")
    return failures


def _public_paths() -> list[Path]:
    paths: set[Path] = set()
    for relative in PUBLIC_FILES:
        paths.add(Path(relative))
    for relative in PUBLIC_ROOTS:
        paths.add(Path(relative))
    return sorted(paths, key=lambda path: str(path).casefold())


def _is_safe_clean_target(target: Path) -> bool:
    try:
        target.relative_to(ROOT / "output")
    except ValueError:
        return False
    return target != ROOT / "output"


if __name__ == "__main__":
    raise SystemExit(main())
