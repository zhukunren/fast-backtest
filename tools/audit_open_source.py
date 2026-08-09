from __future__ import annotations

import argparse
import ast
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
try:
    from audit_public_hygiene import PUBLIC_FILES as _PUBLIC_FILES
except ModuleNotFoundError:
    from tools.audit_public_hygiene import PUBLIC_FILES as _PUBLIC_FILES
PUBLIC_DOC_FILES = tuple(
    relative for relative in _PUBLIC_FILES if relative.startswith("docs/public/")
)

REQUIRED_FILES = (
    "LICENSE",
    "SECURITY.md",
    "CONTRIBUTING.md",
    "CHANGELOG.md",
    "CODE_OF_CONDUCT.md",
    "ROADMAP.md",
    "constraints-ci.txt",
    "python-dependency-audit-policy.json",
    ".github/workflows/release-artifacts.yml",
    "pyproject.toml",
    "MANIFEST.in",
    "examples/quickstart.py",
    "examples/custom_strategy.py",
    "examples/cross_sectional_rank.py",
    "examples/sample_data/prices.csv",
    "examples/sample_data/universe.csv",
    "tools/check_release_artifacts.py",
    "tools/release_artifact_metadata.py",
    "tools/audit_ci_constraints.py",
    "tools/audit_python_dependencies.py",
    "tools/benchmark_public_api.py",
    "tools/audit_public_hygiene.py",
    "tools/audit_sample_data.py",
    "tools/check_release_version.py",
    "tools/export_public_repo.py",
    "tools/smoke_installed_wheel.py",
    "tools/smoke_public_snapshot.py",
    "tests/test_public_documentation_contracts.py",
    *PUBLIC_DOC_FILES,
)

INTERNAL_ROOTS = {
    "app",
    "backtest",
    "config",
    "core",
    "data",
    "integrations",
    "projects",
    "runtime_lifecycle",
    "strategies",
    "strategy_library",
    "tests_support",
    "tools",
    "trading",
    "web",
}

MANIFEST_PRUNES = INTERNAL_ROOTS | {"docs", "output", "tests"}
BASE_DEPENDENCY_DENYLIST = {"flask", "flask-cors", "sqlalchemy", "pymysql", "tushare", "plotly", "matplotlib"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit the public package release surface.")
    parser.add_argument("--quiet", action="store_true", help="Only print failures.")
    args = parser.parse_args(argv)

    failures: list[str] = []
    _check_required_files(failures)
    _check_pyproject(failures)
    _check_manifest(failures)
    _check_public_imports(failures)
    _check_public_docs(failures)
    _check_public_doc_index(failures)

    if failures:
        for failure in failures:
            print(f"[FAIL] {failure}")
        return 1
    if not args.quiet:
        print("[OK] public release surface")
    return 0


def _check_required_files(failures: list[str]) -> None:
    for relative in REQUIRED_FILES:
        if not (ROOT / relative).is_file():
            failures.append(f"missing required file: {relative}")


def _check_pyproject(failures: list[str]) -> None:
    pyproject_path = ROOT / "pyproject.toml"
    if not pyproject_path.is_file():
        return
    data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    project = data.get("project", {})
    if project.get("name") != "jshs":
        failures.append("pyproject project.name must be jshs")
    if project.get("license") != "MIT":
        failures.append("pyproject must use SPDX license expression MIT")
    if project.get("license-files") != ["LICENSE"]:
        failures.append("pyproject must include LICENSE in license-files")
    dependencies = {str(item).split(">", 1)[0].split("=", 1)[0].lower() for item in project.get("dependencies", [])}
    leaked = sorted(dependencies & BASE_DEPENDENCY_DENYLIST)
    if leaked:
        failures.append(f"base dependencies include optional packages: {leaked}")
    optional = project.get("optional-dependencies", {})
    for extra in ("plot", "db", "web", "dev"):
        if extra not in optional:
            failures.append(f"missing optional dependency extra: {extra}")


def _check_manifest(failures: list[str]) -> None:
    manifest_path = ROOT / "MANIFEST.in"
    if not manifest_path.is_file():
        return
    text = manifest_path.read_text(encoding="utf-8")
    for directory in sorted(MANIFEST_PRUNES):
        if f"prune {directory}" not in text:
            failures.append(f"MANIFEST.in must prune {directory}")
    if "recursive-include src/jshs" not in text:
        failures.append("MANIFEST.in must include src/jshs")
    if "recursive-include examples" not in text:
        failures.append("MANIFEST.in must include examples")


def _check_public_imports(failures: list[str]) -> None:
    for path in _public_python_files():
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except SyntaxError as exc:
            failures.append(f"syntax error in {path.relative_to(ROOT)}: {exc}")
            continue
        for node in ast.walk(tree):
            for root in _import_roots(node):
                if root in INTERNAL_ROOTS:
                    failures.append(f"public file imports internal root {root!r}: {path.relative_to(ROOT)}")


def _check_public_docs(failures: list[str]) -> None:
    for path in _public_text_files():
        text = path.read_text(encoding="utf-8")
        for root in sorted(INTERNAL_ROOTS):
            forbidden = (f"from {root}", f"import {root}")
            if any(pattern in text for pattern in forbidden):
                failures.append(f"public doc references internal import {root!r}: {path.relative_to(ROOT)}")


def _check_public_doc_index(failures: list[str]) -> None:
    index_path = ROOT / "docs" / "public" / "README.md"
    if not index_path.is_file():
        return
    index = index_path.read_text(encoding="utf-8")
    for relative in REQUIRED_FILES:
        if not relative.startswith("docs/public/") or relative.endswith("README.md"):
            continue
        name = Path(relative).name
        if name not in index:
            failures.append(f"docs/public/README.md must link {name}")


def _public_python_files() -> list[Path]:
    roots = [ROOT / "src" / "jshs", ROOT / "examples"]
    files: list[Path] = []
    for root in roots:
        if root.exists():
            files.extend(path for path in root.rglob("*.py") if "__pycache__" not in path.parts)
    return sorted(files, key=lambda path: str(path).casefold())


def _public_text_files() -> list[Path]:
    roots = [ROOT / "examples"]
    files = [ROOT / "README.md", *(ROOT / relative for relative in PUBLIC_DOC_FILES)]
    for root in roots:
        if root.exists():
            files.extend(path for path in root.rglob("*.md") if "__pycache__" not in path.parts)
    return sorted(files, key=lambda path: str(path).casefold())


def _import_roots(node: ast.AST) -> list[str]:
    if isinstance(node, ast.Import):
        return [alias.name.split(".", 1)[0] for alias in node.names]
    if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
        return [node.module.split(".", 1)[0]]
    return []


if __name__ == "__main__":
    raise SystemExit(main())
