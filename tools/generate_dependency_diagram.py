"""Generate deterministic dependency graph artifacts from the local import graph."""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Set
from pathlib import Path
from typing import Iterable, Mapping

try:
    from tools.audit_dependency_graph import ROOT as REPOSITORY_ROOT
    from tools.audit_dependency_graph import build_dependency_graph, collect_source_files, find_cycles
except ModuleNotFoundError:  # Direct ``python tools/<script>.py`` execution.
    from audit_dependency_graph import ROOT as REPOSITORY_ROOT  # type: ignore[no-redef]
    from audit_dependency_graph import build_dependency_graph, collect_source_files, find_cycles


DEFAULT_JSON_RELATIVE = Path("output") / "tools" / "dependency_graph.json"
DEFAULT_MMD_RELATIVE = Path("docs") / "architecture" / "generated_dependency_graph.mmd"
DEFAULT_DOT_RELATIVE = Path("output") / "tools" / "dependency_graph.dot"


def _sorted_graph(graph: Mapping[str, Iterable[str]]) -> dict[str, tuple[str, ...]]:
    return {
        str(node): tuple(sorted({str(edge) for edge in edges}, key=str.casefold))
        for node, edges in sorted(graph.items(), key=lambda item: str(item[0]).casefold())
    }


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


def select_graph(module_graph: Mapping[str, Iterable[str]], *, granularity: str) -> dict[str, tuple[str, ...]]:
    normalized = str(granularity).strip().casefold()
    if normalized == "package":
        return package_dependency_graph(module_graph)
    if normalized == "module":
        return _sorted_graph(module_graph)
    raise ValueError(f"unsupported graph granularity: {granularity!r}")


def _node_ids(nodes: Iterable[str]) -> dict[str, str]:
    result: dict[str, str] = {}
    used: set[str] = set()
    for node in sorted({str(item) for item in nodes}, key=str.casefold):
        base = "n_" + re.sub(r"[^A-Za-z0-9_]", "_", node)
        candidate = base
        suffix = 2
        while candidate in used:
            candidate = f"{base}_{suffix}"
            suffix += 1
        result[node] = candidate
        used.add(candidate)
    return result


def _mermaid_escape(value: str) -> str:
    return str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _dot_escape(value: str) -> str:
    return str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _graph_nodes(graph: Mapping[str, Iterable[str]]) -> tuple[str, ...]:
    return tuple(
        sorted(
            {str(node) for node, dependencies in graph.items()}
            | {str(dependency) for dependencies in graph.values() for dependency in dependencies},
            key=str.casefold,
        )
    )


def render_mermaid(
    graph: Mapping[str, Iterable[str]], *, granularity: str, type_only_edges: Set[tuple[str, str]] = frozenset()
) -> str:
    """Render source-to-dependency edges as a stable Mermaid flowchart."""
    normalized_graph = _sorted_graph(graph)
    nodes = _graph_nodes(normalized_graph)
    ids = _node_ids(nodes)
    lines = [
        "%% AUTO-GENERATED FILE. DO NOT EDIT.",
        "%% Source: tools/audit_dependency_graph.py",
        "%% Regenerate: python tools/generate_dependency_diagram.py",
        f"%% Granularity: {str(granularity).strip().casefold()}",
        "%% Dotted edges: imports guarded by TYPE_CHECKING only.",
        "flowchart LR",
    ]
    for node in nodes:
        lines.append(f'    {ids[node]}["{_mermaid_escape(node)}"]')
    for source in sorted(normalized_graph, key=str.casefold):
        for target in normalized_graph[source]:
            arrow = "-. TYPE_CHECKING .->" if (source, target) in type_only_edges else "-->"
            lines.append(f"    {ids[source]} {arrow} {ids[target]}")
    if nodes:
        lines.extend(
            [
                "    classDef package fill:#eef4fb,stroke:#3973a5,color:#102a43;",
                "    class " + ",".join(ids[node] for node in nodes) + " package;",
            ]
        )
    return "\n".join(lines) + "\n"


def render_dot(
    graph: Mapping[str, Iterable[str]], *, granularity: str, type_only_edges: Set[tuple[str, str]] = frozenset()
) -> str:
    """Render the same graph as Graphviz DOT without requiring Graphviz."""
    normalized_graph = _sorted_graph(graph)
    nodes = _graph_nodes(normalized_graph)
    lines = [
        "// AUTO-GENERATED FILE. DO NOT EDIT.",
        "// Regenerate: python tools/generate_dependency_diagram.py --dot-out <path>",
        f"// Granularity: {str(granularity).strip().casefold()}",
        "digraph dependency_graph {",
        "    rankdir=LR;",
        '    node [shape=box, fontname="Segoe UI"];',
    ]
    for node in nodes:
        escaped = _dot_escape(node)
        lines.append(f'    "{escaped}";')
    for source in sorted(normalized_graph, key=str.casefold):
        for target in normalized_graph[source]:
            style = ' [style=dashed, label="TYPE_CHECKING"]' if (source, target) in type_only_edges else ""
            lines.append(f'    "{_dot_escape(source)}" -> "{_dot_escape(target)}"{style};')
    lines.append("}")
    return "\n".join(lines) + "\n"


def build_graph_payload(
    module_graph: Mapping[str, Iterable[str]],
    selected_graph: Mapping[str, Iterable[str]],
    *,
    source_file_count: int,
    granularity: str,
    type_only_edges: Set[tuple[str, str]] = frozenset(),
) -> dict[str, object]:
    normalized_module_graph = _sorted_graph(module_graph)
    normalized_selected_graph = _sorted_graph(selected_graph)
    selected_edges = [
        {"source": source, "target": target}
        for source in sorted(normalized_selected_graph, key=str.casefold)
        for target in normalized_selected_graph[source]
    ]
    cycles = find_cycles(normalized_module_graph)
    return {
        "schema_version": 1,
        "source": "tools/audit_dependency_graph.py",
        "granularity": str(granularity).strip().casefold(),
        "source_file_count": int(source_file_count),
        "module_count": len(normalized_module_graph),
        "node_count": len(_graph_nodes(normalized_selected_graph)),
        "edge_count": len(selected_edges),
        "cycle_count": len(cycles),
        "cycles": [list(cycle) for cycle in cycles],
        "nodes": list(_graph_nodes(normalized_selected_graph)),
        "edges": selected_edges,
        "type_checking_only_edges": [
            edge for edge in selected_edges if (edge["source"], edge["target"]) in type_only_edges
        ],
        "graph": {node: list(dependencies) for node, dependencies in normalized_selected_graph.items()},
    }


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")


def _check(path: Path, expected: str) -> str | None:
    if not path.is_file():
        return f"missing generated file: {path}"
    try:
        actual = path.read_text(encoding="utf-8")
    except OSError as exc:
        return f"cannot read generated file {path}: {exc}"
    if actual != expected:
        return f"generated file is stale: {path}"
    return None


def _output_path(value: Path | None, *, default: Path) -> Path:
    return value.expanduser() if value is not None else default


def _append_check_failure(failures: list[str], path: Path, expected: str) -> None:
    failure = _check(path, expected)
    if failure is not None:
        failures.append(failure)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate deterministic JSON, Mermaid, and optional DOT dependency graphs."
    )
    parser.add_argument("--root", type=Path, default=REPOSITORY_ROOT)
    parser.add_argument(
        "--granularity",
        choices=("package", "module"),
        default="package",
        help="package keeps the architecture view readable; module emits every local module node",
    )
    parser.add_argument("--json-out", type=Path, default=None)
    parser.add_argument("--mmd-out", type=Path, default=None)
    parser.add_argument("--dot-out", type=Path, default=None)
    parser.add_argument(
        "--check",
        action="store_true",
        help="check generated Mermaid output instead of writing it; explicit JSON/DOT paths are checked too",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    root = Path(args.root).expanduser().resolve()
    source_paths = collect_source_files(root)
    module_graph = build_dependency_graph(source_paths, root=root)
    selected_graph = select_graph(module_graph, granularity=args.granularity)
    runtime_module_graph = build_dependency_graph(source_paths, root=root, include_type_checking=False)
    runtime_graph = select_graph(runtime_module_graph, granularity=args.granularity)
    type_only_edges = {
        (source, target)
        for source, targets in selected_graph.items()
        for target in targets
        if target not in runtime_graph[source]
    }
    payload = build_graph_payload(
        module_graph,
        selected_graph,
        source_file_count=len(source_paths),
        granularity=args.granularity,
        type_only_edges=type_only_edges,
    )
    json_text = json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True) + "\n"
    mmd_text = render_mermaid(selected_graph, granularity=args.granularity, type_only_edges=type_only_edges)
    dot_text = render_dot(selected_graph, granularity=args.granularity, type_only_edges=type_only_edges)

    json_path = _output_path(args.json_out, default=root / DEFAULT_JSON_RELATIVE)
    mmd_path = _output_path(args.mmd_out, default=root / DEFAULT_MMD_RELATIVE)
    failures: list[str] = []
    if args.check:
        _append_check_failure(failures, mmd_path, mmd_text)
        if args.json_out is not None:
            _append_check_failure(failures, json_path, json_text)
        if args.dot_out is not None:
            dot_path = _output_path(args.dot_out, default=root / DEFAULT_DOT_RELATIVE)
            _append_check_failure(failures, dot_path, dot_text)
        if failures:
            for failure in failures:
                print(f"[FAIL] {failure}")
            return 1
        print(
            f"[OK] dependency diagram is current: granularity={args.granularity} "
            f"nodes={payload['node_count']} edges={payload['edge_count']} mmd={mmd_path}"
        )
        return 0

    _write(json_path, json_text)
    _write(mmd_path, mmd_text)
    dot_path = None
    if args.dot_out is not None:
        dot_path = _output_path(args.dot_out, default=root / DEFAULT_DOT_RELATIVE)
        _write(dot_path, dot_text)
    print(
        f"[OK] dependency diagrams generated: granularity={args.granularity} "
        f"nodes={payload['node_count']} edges={payload['edge_count']} "
        f"json={json_path} mmd={mmd_path}" + (f" dot={dot_path}" if dot_path is not None else "")
    )
    if payload["cycle_count"]:
        print(f"[WARN] module dependency cycles detected: count={payload['cycle_count']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
