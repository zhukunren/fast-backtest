"""Build an isolated factor-research distribution from the current source snapshot."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools._support import bootstrap_checkout

bootstrap_checkout()

from core import package_source_path
from tools._support.module_inventory import factor_project_source_path
from tools.audit_dependency_graph import build_dependency_graph, collect_source_files

_PROJECT = Path("projects/factor_research")
_RUNTIME_ROOTS = {"core", "factor_library", "factor_runtime", "quant_runtime"}


def _source_paths(root: Path) -> dict[Path, Path]:
    graph = build_dependency_graph(collect_source_files(root), root=root)
    pending = [
        name
        for name in graph
        if name in {"factor_runtime", "quant_runtime", "factor_library"}
        or name.startswith(("factor_runtime.", "quant_runtime.", "factor_library.templates"))
    ]
    dependencies: set[str] = set()
    while pending:
        name = pending.pop()
        if name not in dependencies:
            dependencies.add(name)
            pending.extend(graph.get(name, ()))
            parent = name.rpartition(".")[0]
            if parent in graph:
                pending.append(parent)
    external = sorted({name for name in dependencies if name.partition(".")[0] not in _RUNTIME_ROOTS}, key=str.casefold)
    if external:
        raise ValueError(f"Factor distribution depends on workspace implementations: {external}")

    sources = {Path("LICENSE"): Path("LICENSE")}
    for module in sorted(dependencies, key=str.casefold):
        if module.partition(".")[0] not in {"core", "quant_runtime"}:
            continue
        package_path = Path(*module.split("."))
        initializer = package_path / "__init__.py"
        path = initializer if package_source_path(root, initializer).is_file() else package_path.with_suffix(".py")
        sources[path] = package_source_path(root, path).relative_to(root)
        for parent in path.parents:
            initializer = parent / "__init__.py"
            if parent != Path(".") and package_source_path(root, initializer).is_file():
                sources[initializer] = package_source_path(root, initializer).relative_to(root)

    project_paths = [root / _PROJECT / "__main__.py", *(root / _PROJECT / "src").rglob("*")]
    for path in sorted(project_paths, key=lambda path: path.as_posix().casefold()):
        relative = path.relative_to(root)
        target = factor_project_source_path(relative.as_posix())
        if target is not None:
            sources[Path(target)] = relative
    required = {
        Path("factor_runtime/__init__.py"),
        Path("factor_runtime/_api.py"),
        Path("factor_runtime/cli.py"),
        Path("factor_library/templates/__init__.py"),
        Path("quant_runtime/__init__.py"),
        Path("core/__init__.py"),
    }
    missing = sorted((path.as_posix() for path in required - sources.keys()), key=str.casefold)
    if missing:
        raise FileNotFoundError(f"Missing factor distribution sources: {missing}")
    return sources


def _selected_dependencies(entries: list[str], names: tuple[str, ...]) -> list[str]:
    from packaging.requirements import Requirement

    by_name = {Requirement(entry).name.casefold(): entry for entry in entries}
    return [by_name[name] for name in names]


def _stage_distribution(root: Path, stage: Path) -> str:
    metadata = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    project = metadata["project"]
    build = metadata["build-system"]
    version = str(project["version"])
    runtime_dependencies = _selected_dependencies(project["dependencies"], ("numpy", "pandas"))
    plot_dependencies = _selected_dependencies(project["optional-dependencies"]["plot"], ("matplotlib",))
    parquet_dependencies = _selected_dependencies(project["dependencies"], ("pyarrow",))
    files: dict[str, dict[str, str]] = {}
    for target, relative in sorted(_source_paths(root).items(), key=lambda item: item[0].as_posix().casefold()):
        source = root / relative
        if source.resolve() != source.absolute():
            raise ValueError(f"Factor distribution source must not be a symlink: {relative}")
        content = source.read_bytes()
        destination = stage / target
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)
        files[target.as_posix()] = {"source": relative.as_posix(), "sha256": hashlib.sha256(content).hexdigest()}

    provenance = {"workspace_version": version, "files": files}
    (stage / "factor_runtime/build_source.json").write_text(
        json.dumps(provenance, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (stage / "README.md").write_text(
        "# JSHS Factor Research\n\n"
        "Install this distribution in a separate Python environment.\n"
        "Run `jshs-factor --help` or `python -m projects.factor_research --help`.\n"
        "The bundled shared runtime is recorded in `factor_runtime/build_source.json`.\n",
        encoding="utf-8",
        newline="\n",
    )
    (stage / "pyproject.toml").write_text(
        f"""[build-system]
requires = {json.dumps(build["requires"])}
build-backend = {json.dumps(build["build-backend"])}

[project]
name = "jshs-factor-research"
version = {json.dumps(version)}
description = "Standalone JSHS factor research with a pinned shared source snapshot."
readme = "README.md"
requires-python = {json.dumps(project["requires-python"])}
license = "MIT"
license-files = ["LICENSE"]
dependencies = {json.dumps(runtime_dependencies)}

[project.optional-dependencies]
plot = {json.dumps(plot_dependencies)}
parquet = {json.dumps(parquet_dependencies)}

[project.scripts]
jshs-factor = "factor_runtime.cli:main"

[tool.setuptools.packages.find]
include = [
    "core", "core.*",
    "quant_runtime", "quant_runtime.*",
    "factor_runtime", "factor_library", "factor_library.*",
    "projects.factor_research",
]

[tool.setuptools.package-data]
factor_runtime = ["build_source.json"]
"factor_library.templates" = ["*_template.config.ini", "README.md"]
""",
        encoding="utf-8",
        newline="\n",
    )
    return version


def build_distribution(root: Path, output_root: Path) -> Path:
    root = root.resolve()
    output_root = output_root.resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".factor-build-", dir=output_root) as temporary:
        workspace = Path(temporary)
        stage = workspace / "source"
        artifacts = workspace / "artifacts"
        version = _stage_distribution(root, stage)
        subprocess.run(
            [sys.executable, "-m", "build", "--no-isolation", "--outdir", str(artifacts)], cwd=stage, check=True
        )
        destination = output_root / f"jshs-factor-research-{version}-{workspace.name.removeprefix('.factor-build-')}"
        if destination.exists():
            raise FileExistsError(destination)
        return artifacts.rename(destination)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outdir", type=Path, default=ROOT / "output/factor_research_distribution")
    args = parser.parse_args(argv)
    print(f"Factor distribution written to {build_distribution(ROOT, args.outdir)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
