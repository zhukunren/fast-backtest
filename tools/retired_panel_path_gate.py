"""Static gate for retired per-stock panel compatibility paths.

The V1 panel contract invokes each formula once for the sealed panel.  This
module is intentionally small and dependency-free so CI can run it before any
data-backed test.
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
_PANEL_MODE_RE = re.compile(r"[\"']execution_mode[\"']\s*:\s*[\"']panel[\"']")
_FOR_STOCK_ID_RE = re.compile(r"\bfor\s+stock_id\b")
_RETIRED_ACTIVITY_HELPERS = (
    "_add_single_stock_features",
    "_compute_stock_features",
    "_compute_stock_signals",
    "build_market_features",
)


def _python_files(root: Path) -> tuple[Path, ...]:
    candidates: list[Path] = []
    for base in (
        root / "strategies" / "templates",
        root / "strategy_library",
        root / "web" / "strategy_library",
    ):
        if not base.is_dir():
            continue
        candidates.extend(
            path
            for path in base.rglob("*.py")
            if "/web_cache/" not in f"/{path.relative_to(root).as_posix()}/"
            and "/logs/" not in f"/{path.relative_to(root).as_posix()}/"
        )
    return tuple(sorted(set(candidates), key=lambda path: str(path).casefold()))


def _is_strategy_module(path: Path, source: str) -> bool:
    try:
        tree = ast.parse(source, filename=str(path))
    except SyntaxError:
        return False
    return any(isinstance(node, ast.ClassDef) and node.name == "Strategy" for node in tree.body)


def _is_panel_strategy(source: str) -> bool:
    # Every V1 Strategy without an explicit mode is treated as panel by the
    # loader; keep the fallback here so newly authored modules are covered.
    if _PANEL_MODE_RE.search(source):
        return True
    return '"execution_mode": "single"' not in source and "'execution_mode': 'single'" not in source


def _call_has_keyword(node: ast.Call, name: str) -> bool:
    return any(keyword.arg == name for keyword in node.keywords)


def _builder_call_count(tree: ast.AST, function_name: str) -> int | None:
    function = next(
        (
            node
            for node in getattr(tree, "body", ())
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == function_name
        ),
        None,
    )
    if function is None:
        return None
    return sum(
        1
        for node in ast.walk(function)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "builder"
    )


def _scan_frame_compute(repo: Path) -> list[str]:
    frame_path = repo / "strategies" / "frame_compute.py"
    if not frame_path.is_file():
        return []
    failures: list[str] = []
    frame_source = frame_path.read_text(encoding="utf-8")
    for token in (
        "panel_mode",
        "stock_slice",
        "_stock_count",
        "_allocate_aligned_columns",
        "_write_aligned_columns",
    ):
        if token in frame_source:
            failures.append(f"strategies/frame_compute.py contains retired token {token!r}")
    if _FOR_STOCK_ID_RE.search(frame_source):
        failures.append("strategies/frame_compute.py contains a stock_id loop")
    try:
        frame_tree = ast.parse(frame_source, filename=str(frame_path))
    except SyntaxError as exc:
        failures.append(f"strategies/frame_compute.py: syntax error: {exc}")
        return failures
    for function_name in ("compute_feature_batch", "compute_signal_batch"):
        count = _builder_call_count(frame_tree, function_name)
        if count != 1:
            failures.append(
                f"strategies/frame_compute.py:{function_name} "
                f"must call builder exactly once; got {count}"
            )
    return failures


def _scan_strategy_path(repo: Path, path: Path) -> list[str]:
    source = path.read_text(encoding="utf-8")
    relative = path.relative_to(repo).as_posix()
    failures = [
        f"{relative}: retired helper {retired_name!r} is present"
        for retired_name in _RETIRED_ACTIVITY_HELPERS
        if re.search(rf"\b{re.escape(retired_name)}\b", source)
    ]
    if not _is_strategy_module(path, source) or not _is_panel_strategy(source):
        return failures
    try:
        tree = ast.parse(source, filename=relative)
    except SyntaxError as exc:
        failures.append(f"{relative}: syntax error: {exc}")
        return failures
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if _call_has_keyword(node, "panel_mode"):
                failures.append(f"{relative}:{node.lineno}: panel_mode is retired")
            if isinstance(node.func, ast.Attribute) and node.func.attr == "stock_slice":
                failures.append(f"{relative}:{node.lineno}: stock_slice is retired")
        elif isinstance(node, ast.For):
            target = ast.unparse(node.target) if hasattr(ast, "unparse") else ""
            if "stock_id" in target:
                failures.append(f"{relative}:{node.lineno}: stock_id loop is retired")
    return failures


def scan(root: Path | None = None) -> tuple[str, ...]:
    """Return deterministic human-readable gate failures."""
    repo = Path(root or ROOT).resolve()
    failures = _scan_frame_compute(repo)

    for path in _python_files(repo):
        failures.extend(_scan_strategy_path(repo, path))

    return tuple(sorted(set(failures), key=str.casefold))


def main(argv: list[str] | None = None) -> int:
    _ = argv
    failures = scan()
    if failures:
        for failure in failures:
            print(f"[FAIL] {failure}", file=sys.stderr)
        return 1
    print("retired panel path gate: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["ROOT", "main", "scan"]
