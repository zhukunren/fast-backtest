"""Build deterministic counts for the supported public surface."""
from __future__ import annotations

import ast
from collections.abc import Iterable
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any


ROUTE_DECORATOR_NAMES = frozenset({"delete", "get", "head", "options", "patch", "post", "put", "route"})
EXCLUDED_WEB_PREFIXES = ("web/data/", "web/strategy_library/", "web/tests/")


def _normalize(path: str | Path) -> str:
    return PurePosixPath(str(path).replace("\\", "/").strip()).as_posix().removeprefix("./")


def _web_source_files(root: Path) -> list[Path]:
    web_root = root / "web"
    if not web_root.is_dir():
        return []
    candidates = []
    for path in web_root.rglob("*.py"):
        relative = _normalize(path.relative_to(root))
        if relative.startswith(EXCLUDED_WEB_PREFIXES) or "__pycache__/" in relative:
            continue
        try:
            if path.is_file():
                candidates.append(path)
        except OSError:
            continue
    return sorted(candidates, key=lambda path: _normalize(path.relative_to(root)).casefold())


def _is_route_decorator(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in ROUTE_DECORATOR_NAMES
    )


def _route_declaration_count(tree: ast.AST) -> int:
    count = 0
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            count += sum(_is_route_decorator(item) for item in node.decorator_list)
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "add_url_rule"
        ):
            count += 1
    return count


def _route_declarations(root: Path) -> tuple[dict[str, int], list[str]]:
    counts: dict[str, int] = {}
    failures: list[str] = []
    for path in _web_source_files(root):
        relative = _normalize(path.relative_to(root))
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=relative)
        except (OSError, SyntaxError, UnicodeError) as exc:
            failures.append(f"{relative}: cannot inspect route declarations ({type(exc).__name__})")
            continue
        count = _route_declaration_count(tree)
        if count:
            counts[relative] = count
    return dict(sorted(counts.items(), key=lambda item: item[0].casefold())), failures


def _declared_paths(
    root: Path,
    values: Iterable[object],
    *,
    label: str,
) -> tuple[list[str], list[str]]:
    paths = sorted((_normalize(str(value)) for value in values), key=str.casefold)
    failures: list[str] = []
    if len(paths) != len(set(paths)):
        failures.append(f"{label} contains duplicate paths")
    for relative in paths:
        parts = PurePosixPath(relative).parts
        if (
            not relative
            or PurePosixPath(relative).is_absolute()
            or PureWindowsPath(relative).is_absolute()
            or ".." in parts
        ):
            failures.append(f"{label} contains an invalid relative path: {relative!r}")
            continue
        try:
            exists = (root / relative).is_file()
        except OSError:
            exists = False
        if not exists:
            failures.append(f"{label} references missing file: {relative}")
    return paths, failures


def collect_public_surface_metrics(
    *,
    root: Path,
    public_cli_paths: Iterable[object],
    facade_modules: Iterable[object],
    compatibility_entries: Iterable[object],
) -> dict[str, Any]:
    root = Path(root).resolve()
    public_cli, cli_failures = _declared_paths(root, public_cli_paths, label="public CLI")
    facades, facade_failures = _declared_paths(root, facade_modules, label="facade modules")
    compatibility, compatibility_failures = _declared_paths(
        root,
        compatibility_entries,
        label="compatibility entries",
    )
    route_counts, route_failures = _route_declarations(root)
    return {
        "public_cli_count": len(public_cli),
        "route_declaration_count": sum(route_counts.values()),
        "route_declarations_by_file": route_counts,
        "facade_module_count": len(facades),
        "facade_modules": facades,
        "compatibility_entry_count": len(compatibility),
        "compatibility_entries": compatibility,
        "failures": [*cli_failures, *facade_failures, *compatibility_failures, *route_failures],
    }


__all__ = ["collect_public_surface_metrics"]
