"""Screen, hash and load one source snapshot, independent of author protocols."""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import linecache
import sys
from pathlib import Path

from .identity import file_sha256


def _unfinished_hooks(tree: ast.AST) -> list[dict]:
    issues = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef) or node.name != "Strategy":
            continue
        for hook in node.body:
            if not isinstance(hook, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if hook.name not in {"build_features", "compute_signals"}:
                continue
            body = list(hook.body)
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                if isinstance(body[0].value.value, str):
                    body = body[1:]
            if len(body) != 1 or not isinstance(body[0], ast.Raise) or body[0].exc is None:
                continue
            target = body[0].exc.func if isinstance(body[0].exc, ast.Call) else body[0].exc
            if isinstance(target, ast.Name) and target.id == "NotImplementedError":
                issues.append(
                    {
                        "line": body[0].lineno,
                        "code": "unfinished_formula",
                        "message": "author the neutral formula hooks",
                    }
                )
    return issues


def source_checks(path: Path, *, code: str | None = None) -> list[dict]:
    """Direct syntax diagnostics, not a sandbox or proof of prefix causality."""
    from strategies.code_security import validate_strategy_code_security

    if code is None:
        code = Path(path).read_text(encoding="utf-8-sig")
    try:
        validate_strategy_code_security(code, source=str(path))
    except ValueError as exc:
        return [{"line": 0, "code": "framework_source_policy", "message": str(exc)}]
    tree = ast.parse(code)
    issues = _unfinished_hooks(tree)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [alias.name for alias in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            for name in names:
                if (
                    name.startswith(("backtest.", "core.", "data.", "quant_runtime.", "strategies."))
                    and name != "strategies.api"
                ):
                    issues.append(
                        {"line": node.lineno, "code": "private_api", "message": "strategy code must use strategies.api"}
                    )
        if isinstance(node, (ast.Global, ast.Nonlocal)):
            issues.append(
                {
                    "line": node.lineno,
                    "code": "mutable_shared_state",
                    "message": "formula callbacks must not mutate shared state",
                }
            )
        if isinstance(node, ast.Call):
            name = (
                node.func.attr
                if isinstance(node.func, ast.Attribute)
                else node.func.id
                if isinstance(node.func, ast.Name)
                else ""
            )
            if name in {"eval", "exec", "bfill", "backfill"}:
                issues.append(
                    {
                        "line": node.lineno,
                        "code": "unsafe_or_noncausal",
                        "message": f"{name} is not allowed in batch formulas",
                    }
                )
            if name in {"shift", "pct_change", "stock_shift", "stock_pct_change"}:
                period = next((kw.value for kw in node.keywords if kw.arg == "periods"), None)
                position = 2 if name.startswith("stock_") else 0
                if period is None and len(node.args) > position:
                    period = node.args[position]
                if isinstance(period, ast.UnaryOp) and isinstance(period.op, ast.USub):
                    issues.append(
                        {
                            "line": node.lineno,
                            "code": "future_period",
                            "message": "negative lag/return periods are forbidden",
                        }
                    )
            if name in {"rolling", "stock_rolling"}:
                if any(
                    kw.arg == "center" and isinstance(kw.value, ast.Constant) and kw.value.value is True
                    for kw in node.keywords
                ):
                    issues.append(
                        {"line": node.lineno, "code": "centered_window", "message": "centered windows read future data"}
                    )
    return sorted(issues, key=lambda item: (item["line"], item["code"]))


def load_source_owner(path: Path):
    """Screen, hash and load the same source bytes for either authoring protocol."""

    path = Path(path).resolve()
    source_bytes = path.read_bytes()
    source_text = source_bytes.decode("utf-8-sig")
    issues = source_checks(path, code=source_text)
    if issues:
        raise ValueError(f"source checks failed: {issues}")
    source_hash = hashlib.sha256(source_bytes).hexdigest()
    module_name = f"_strategy_lab_source_{source_hash}"
    specification = importlib.util.spec_from_file_location(module_name, path)
    if specification is None or specification.loader is None:
        raise ValueError(f"cannot load batch source: {path}")
    module = importlib.util.module_from_spec(specification)
    sys.modules[module_name] = module
    try:
        linecache.cache[str(path)] = (len(source_bytes), None, source_text.splitlines(keepends=True), str(path))
        exec(compile(source_text, str(path), "exec"), module.__dict__)
        module.__strategy_source_sha256__ = source_hash
        module.__strategy_source_path__ = str(path)
        if file_sha256(path) != source_hash:
            raise ValueError("source changed during loading")
    except BaseException:
        sys.modules.pop(module_name, None)
        raise
    return module, source_bytes, source_text, source_hash
