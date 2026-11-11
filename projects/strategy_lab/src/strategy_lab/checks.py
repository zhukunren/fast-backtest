from __future__ import annotations

import ast
from pathlib import Path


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


def check_program(source: Path, *, profile: Path | None = None, samples: int = 8) -> dict:
    issues = source_checks(source)
    if issues:
        return {"ok": False, "stage": "source", "issues": issues}
    from strategies.api import LoadedStrategyDescriptor

    from .engine import preflight_descriptor
    from .program import BatchProgram

    program = BatchProgram(source)
    cfg = None
    if profile is not None:
        from .engine import load_profile

        cfg, _ = load_profile(profile, output_root=Path(source).resolve().parent / "output" / "check")
    indices = sorted({index * (program.capacity - 1) // max(1, samples - 1) for index in range(max(1, samples))})
    checked = []
    runtime_issues = []
    for index in indices:
        parameters = program.proposal(index, seed=0)
        if not program.accepts(parameters):
            continue
        strategy = program.make_strategy(parameters)
        descriptor = LoadedStrategyDescriptor.build(
            module_path=str(program.path), strategy=strategy, module=program.module
        )
        try:
            preflight_descriptor(descriptor, cfg)
        except ValueError as exc:
            runtime_issues.append({"code": "runtime_preflight", "parameters": parameters, "message": str(exc)})
        checked.append(
            {
                "parameters": parameters,
                "logic_id": program.logic_id(parameters),
                "contract_hash": descriptor.contract_hash,
                "plan_hash": descriptor.plan.plan_hash,
                "configured_capabilities": list(descriptor.requirements.capabilities),
                "cross_section_specs": [item.to_dict() for item in descriptor.advanced.cross_section_specs],
            }
        )
    report = {
        "ok": bool(checked) and not runtime_issues,
        "stage": "runtime_preflight" if runtime_issues else "compiled_samples",
        "issues": runtime_issues,
        "program": program.identity,
        "raw_capacity": program.capacity,
        "count_unit": program.count_unit,
        "sample_count": len(checked),
        "source_owner": program.source_sha256,
        "formula_shape_id": program.formula_shape_id,
        "declared_capabilities": sorted(set(program.spec.get("capabilities", [])), key=str.casefold),
        "formula_shape_scope": "syntax grouping only; not proof of economic or behavioral independence",
        "samples": checked,
        "scope": "direct source checks + sampled compilation; not all-candidate or financial/prefix validation",
    }
    if profile is not None:
        from .engine import capability_report

        capabilities = capability_report(program, cfg)
        report["capability_report"] = capabilities
        composition = capabilities["composition"] or {}
        if composition.get("unsupported") or composition.get("conflicts"):
            report["ok"] = False
    return report
