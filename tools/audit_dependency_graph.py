"""Audit local import dependencies for cycles in the active product surface."""

from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path, PurePosixPath
from typing import Iterable, Mapping

if str(Path(__file__).resolve().parents[1]) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools._support.module_inventory import factor_project_source_path, import_relative_path, workspace_python_paths

ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOTS = frozenset(
    {
        "app",
        "backtest",
        "config",
        "core",
        "data",
        "factor_library",
        "factor_runtime",
        "quant_runtime",
        "runtime_lifecycle",
        "strategies",
        "strategy_library",
        "tools",
        "trading",
        "web",
    }
)
EXCLUDED_PARTS = frozenset({"__pycache__", "node_modules", "web_cache"})


def _normalize(path: str | Path) -> str:
    return PurePosixPath(str(path).replace("\\", "/").strip()).as_posix().removeprefix("./")


def _module_name(relative: str) -> str | None:
    factor_source = factor_project_source_path(relative)
    path = PurePosixPath(factor_source or import_relative_path(_normalize(relative)))
    if not path.parts or (path.parts[0] not in SOURCE_ROOTS and factor_source is None):
        return None
    if any(part in EXCLUDED_PARTS for part in path.parts):
        return None
    if path.suffix != ".py" or path.name == "conftest.py":
        return None
    if path.name == "__init__.py":
        parts = path.parts[:-1]
    else:
        parts = path.with_suffix("").parts
    return ".".join(parts) or None


def collect_source_files(root: Path = ROOT) -> list[Path]:
    paths = [root / path for path in workspace_python_paths(root)]
    return sorted(
        {
            path.resolve()
            for path in paths
            if path.is_file() and _module_name(path.resolve().relative_to(root.resolve()).as_posix())
        },
        key=lambda path: str(path).casefold(),
    )


def _local_module_candidates(module: str, local_modules: set[str]) -> set[str]:
    if module in local_modules:
        return {module}
    parts = module.split(".")
    for index in range(len(parts) - 1, 0, -1):
        candidate = ".".join(parts[:index])
        if candidate in local_modules:
            return {candidate}
    return set()


def _resolve_relative(module: str, level: int, imported: str | None, *, is_package: bool = False) -> str:
    package_parts = module.split(".")
    if package_parts and not is_package:
        package_parts = package_parts[:-1]
    parent_count = max(0, level - 1)
    if parent_count:
        package_parts = package_parts[: max(0, len(package_parts) - parent_count)]
    return ".".join((*package_parts, *(imported or "").split("."))).strip(".")


def _type_checking_nodes(tree: ast.Module) -> set[ast.AST]:
    guards: set[str] = set()
    typing_packages = {"typing", "typing_extensions"}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and not node.level and node.module in typing_packages:
            guards.update(alias.asname or alias.name for alias in node.names if alias.name == "TYPE_CHECKING")
        elif isinstance(node, ast.Import):
            guards.update(
                f"{alias.asname or alias.name}.TYPE_CHECKING" for alias in node.names if alias.name in typing_packages
            )
    if not guards:
        return set()
    return {
        descendant
        for node in ast.walk(tree)
        if isinstance(node, ast.If) and ast.unparse(node.test) in guards
        for statement in node.body
        for descendant in ast.walk(statement)
    }


def imported_module_names(
    path: Path, *, module: str, local_modules: set[str], include_type_checking: bool = True
) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    skipped_nodes = set() if include_type_checking else _type_checking_nodes(tree)
    names: set[str] = set()
    for node in ast.walk(tree):
        if node in skipped_nodes:
            continue
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = (
                _resolve_relative(module, node.level, node.module, is_package=path.name == "__init__.py")
                if node.level
                else node.module
            )
            if not base:
                continue
            aliases = [alias.name for alias in node.names if alias.name != "*"]
            qualified = [f"{base}.{name}" for name in aliases]
            module_aliases = [name for name in qualified if name in local_modules]
            names.update(module_aliases or [base])
    return names


def build_dependency_graph(
    paths: Iterable[Path], *, root: Path = ROOT, include_type_checking: bool = True
) -> dict[str, tuple[str, ...]]:
    records: dict[str, Path] = {}
    for path in paths:
        relative = path.resolve().relative_to(root.resolve()).as_posix()
        module = _module_name(relative)
        if module is not None and (module not in records or factor_project_source_path(relative) is not None):
            records[module] = path
    local_modules = set(records)
    graph: dict[str, tuple[str, ...]] = {}
    for module in sorted(records, key=str.casefold):
        imported = imported_module_names(
            records[module], module=module, local_modules=local_modules, include_type_checking=include_type_checking
        )
        dependencies = sorted(
            {
                candidate
                for name in imported
                for candidate in _local_module_candidates(name, local_modules)
                if candidate != module
            },
            key=str.casefold,
        )
        graph[module] = tuple(dependencies)
    return graph


def package_dependency_graph(module_graph: Mapping[str, Iterable[str]]) -> dict[str, tuple[str, ...]]:
    """Collapse a module graph to top-level Python package dependencies."""
    packages: set[str] = set()
    edges: dict[str, set[str]] = {}
    for module, dependencies in module_graph.items():
        source_package = str(module).split(".", 1)[0]
        packages.add(source_package)
        edges.setdefault(source_package, set())
        for dependency in dependencies:
            target_package = str(dependency).split(".", 1)[0]
            packages.add(target_package)
            if target_package != source_package:
                edges[source_package].add(target_package)
    return {
        package: tuple(sorted(edges.get(package, set()), key=str.casefold))
        for package in sorted(packages, key=str.casefold)
    }


def find_cycles(graph: Mapping[str, Iterable[str]]) -> list[tuple[str, ...]]:
    adjacency = {node: tuple(sorted(set(edges), key=str.casefold)) for node, edges in graph.items()}
    for node, edges in tuple(adjacency.items()):
        adjacency.setdefault(node, tuple())
        for edge in edges:
            adjacency.setdefault(edge, tuple())
    index = 0
    indices: dict[str, int] = {}
    lowlinks: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    components: list[tuple[str, ...]] = []

    def visit(node: str) -> None:
        nonlocal index
        indices[node] = index
        lowlinks[node] = index
        index += 1
        stack.append(node)
        on_stack.add(node)
        for neighbor in adjacency[node]:
            if neighbor not in indices:
                visit(neighbor)
                lowlinks[node] = min(lowlinks[node], lowlinks[neighbor])
            elif neighbor in on_stack:
                lowlinks[node] = min(lowlinks[node], indices[neighbor])
        if lowlinks[node] != indices[node]:
            return
        component: list[str] = []
        while True:
            member = stack.pop()
            on_stack.remove(member)
            component.append(member)
            if member == node:
                break
        if len(component) > 1:
            components.append(tuple(sorted(component, key=str.casefold)))
        elif node in adjacency[node]:
            components.append((node,))

    for node in sorted(adjacency, key=str.casefold):
        if node not in indices:
            visit(node)
    return sorted(components, key=lambda component: tuple(item.casefold() for item in component))


def audit_dependency_graph(root: Path = ROOT) -> dict[str, object]:
    graph = build_dependency_graph(collect_source_files(root), root=root)
    cycles = find_cycles(graph)
    package_graph = package_dependency_graph(graph)
    package_cycles = find_cycles(package_graph)
    return {
        "schema_version": 1,
        "ok": not cycles and not package_cycles,
        "module_count": len(graph),
        "edge_count": sum(len(edges) for edges in graph.values()),
        "cycle_count": len(cycles),
        "cycles": [list(cycle) for cycle in cycles],
        "package_count": len(package_graph),
        "package_edge_count": sum(len(edges) for edges in package_graph.values()),
        "package_cycle_count": len(package_cycles),
        "package_cycles": [list(cycle) for cycle in package_cycles],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit local Python module and package imports for cycles.")
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args(argv)
    payload = audit_dependency_graph(ROOT)
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    if not payload["ok"]:
        for cycle in payload["cycles"]:
            print(f"[FAIL] dependency cycle: {' -> '.join(cycle)}")
        for cycle in payload["package_cycles"]:
            print(f"[FAIL] package dependency cycle among {', '.join(cycle)}")
        return 1
    print(
        f"[OK] dependency graph: modules={payload['module_count']} edges={payload['edge_count']} cycles=0 "
        f"packages={payload['package_count']} package_edges={payload['package_edge_count']} package_cycles=0"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
