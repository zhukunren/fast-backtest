"""Static guardrails for template-generated strategy modules."""
from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path
from typing import Any, Iterable


REQUIRED_FUNCTIONS = ("trade_function",)
OPTIONAL_PANEL_HOOKS = ("build_panel_features", "build_panel_signals")
FORBIDDEN_CALLS = ("get_config",)
ALLOWED_DIRECTIONS = {"", "buy", "sell", "hold"}


def _read_source(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _function_defs(tree: ast.AST) -> dict[str, ast.FunctionDef | ast.AsyncFunctionDef]:
    return {
        node.name: node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def _call_name(node: ast.Call) -> str:
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return ""


def _assigned_direction_literals(tree: ast.AST) -> set[str]:
    values: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign | ast.AnnAssign):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        target_text = " ".join(ast.dump(target) for target in targets)
        if "direction" not in target_text:
            continue
        value = node.value
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            values.add(value.value)
    return values


def _has_sort_before_rolling(func: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    source = ast.unparse(func) if hasattr(ast, "unparse") else ""
    if "rolling(" not in source and ".rolling" not in source and ".shift(" not in source:
        return True
    return "sort_values" in source and "trade_date" in source


def _has_input_copy(func: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    source = ast.unparse(func) if hasattr(ast, "unparse") else ""
    return ".copy(" in source


def check_strategy_source(
    source: str,
    *,
    path: str = "<source>",
    allow_get_config: bool = False,
) -> dict[str, Any]:
    try:
        tree = ast.parse(source, filename=path)
    except SyntaxError as exc:
        return {
            "ok": False,
            "path": path,
            "issues": [{"severity": "error", "code": "syntax_error", "message": str(exc)}],
        }

    funcs = _function_defs(tree)
    issues: list[dict[str, str]] = []
    if not any(name in funcs for name in (*REQUIRED_FUNCTIONS, "build_v2_signals")):
        issues.append(
            {
                "severity": "error",
                "code": "missing_function",
                "message": "missing trade_function() or build_v2_signals()",
            }
        )

    for node in ast.walk(tree):
        if allow_get_config:
            break
        if isinstance(node, ast.Call) and _call_name(node) in FORBIDDEN_CALLS:
            issues.append(
                {
                    "severity": "error",
                    "code": "forbidden_global_config",
                    "message": f"{path}:{getattr(node, 'lineno', '?')} calls {_call_name(node)}()",
                }
            )

    for name in ("trade_function", *OPTIONAL_PANEL_HOOKS):
        func = funcs.get(name)
        if func is None:
            continue
        if not _has_sort_before_rolling(func):
            issues.append(
                {
                    "severity": "error",
                    "code": "rolling_without_trade_date_sort",
                    "message": f"{name}() uses rolling/shift without visible trade_date sort_values",
                }
            )
        if name == "trade_function" and not _has_input_copy(func):
            issues.append(
                {
                    "severity": "warning",
                    "code": "trade_function_without_copy",
                    "message": "trade_function() should copy the input frame before assigning columns",
                }
            )

    invalid_directions = sorted(_assigned_direction_literals(tree) - ALLOWED_DIRECTIONS, key=str.casefold)
    if invalid_directions:
        issues.append(
            {
                "severity": "error",
                "code": "invalid_direction_literal",
                "message": f"invalid direction literal(s): {invalid_directions}",
            }
        )

    return {
        "ok": not any(issue["severity"] == "error" for issue in issues),
        "path": path,
        "functions": sorted(funcs, key=str.casefold),
        "has_panel_features": "build_panel_features" in funcs,
        "has_panel_signals": "build_panel_signals" in funcs,
        "has_v2_signals": "build_v2_signals" in funcs,
        "issues": issues,
    }


def check_strategy_files(paths: Iterable[Path], *, allow_get_config: bool = False) -> dict[str, Any]:
    reports = [
        check_strategy_source(_read_source(path), path=str(path), allow_get_config=allow_get_config)
        for path in paths
    ]
    return {
        "ok": all(report["ok"] for report in reports),
        "strategy_count": len(reports),
        "reports": reports,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run static quality checks for generated strategy modules.")
    parser.add_argument("paths", nargs="+", help="Strategy .py files to check.")
    parser.add_argument(
        "--allow-get-config",
        action="store_true",
        help="Allow legacy strategies that read config directly; intended only for migration audits.",
    )
    parser.add_argument("--json-out", default="", help="Optional output JSON path.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    payload = check_strategy_files(
        (Path(path) for path in args.paths),
        allow_get_config=bool(args.allow_get_config),
    )
    if str(args.json_out or "").strip():
        out = Path(args.json_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({"ok": payload["ok"], "strategy_count": payload["strategy_count"]}, ensure_ascii=True, sort_keys=True))
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
