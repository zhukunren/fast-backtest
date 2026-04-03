from __future__ import annotations

import argparse
import ast
import importlib
import sys
from pathlib import Path
from typing import Callable


RESEARCH_ROOT = Path(__file__).resolve().parent
ENTRY_EXCLUDES = frozenset({"__init__", "__main__", "cli"})


def _defines_main(path: Path) -> bool:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except SyntaxError:
        return False
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "main":
            return True
    return False


def discover_research_entrypoints(*, research_root: Path | None = None) -> list[str]:
    root = research_root or RESEARCH_ROOT
    entries: list[str] = []
    for path in sorted(root.glob("*.py"), key=lambda p: p.name.casefold()):
        stem = path.stem
        if stem.startswith("_") or stem in ENTRY_EXCLUDES:
            continue
        if not _defines_main(path):
            continue
        entries.append(stem)
    return entries


def resolve_research_entrypoint(name: str) -> str:
    raw = str(name or "").strip()
    if not raw:
        raise ValueError("research 入口不能为空")
    if raw.startswith("research."):
        return raw
    return f"research.{raw}"


def run_research_entrypoint(name: str, argv: list[str] | None = None) -> int:
    module_name = resolve_research_entrypoint(name)
    module = importlib.import_module(module_name)
    main_func = getattr(module, "main", None)
    if not callable(main_func):
        raise ValueError(f"{module_name} 未定义可调用的 main()")

    args = list(argv or [])
    if args and args[0] == "--":
        args = args[1:]

    old_argv = sys.argv[:]
    try:
        sys.argv = [module_name, *args]
        result = main_func()
    finally:
        sys.argv = old_argv

    if result is None:
        return 0
    if isinstance(result, int):
        return result
    raise TypeError(f"{module_name}.main() 必须返回 int | None，当前为 {type(result).__name__}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="research 子系统统一入口")
    subparsers = parser.add_subparsers(dest="command", required=True)

    list_parser = subparsers.add_parser("list", help="列出可运行的 research 入口")
    list_parser.add_argument("--prefix", default="", help="按前缀过滤入口名")

    run_parser = subparsers.add_parser("run", help="运行指定的 research 入口")
    run_parser.add_argument("entry", help="入口名，如 search_broad_template_candidates")
    run_parser.add_argument("args", nargs=argparse.REMAINDER, help="传递给入口 main() 的参数")
    return parser


def main(argv: list[str] | None = None, *, printer: Callable[[str], None] = print) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "list":
        prefix = str(args.prefix or "").strip().casefold()
        entries = [
            name
            for name in discover_research_entrypoints()
            if not prefix or name.casefold().startswith(prefix)
        ]
        for name in entries:
            printer(name)
        return 0

    if args.command == "run":
        return run_research_entrypoint(args.entry, list(args.args))

    parser.error(f"unsupported command: {args.command}")
    return 2


__all__ = [
    "_defines_main",
    "build_parser",
    "discover_research_entrypoints",
    "main",
    "resolve_research_entrypoint",
    "run_research_entrypoint",
]
