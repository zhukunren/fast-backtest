from __future__ import annotations

import ast


def validate_factor_structure(code: str) -> list[str]:
    errors: list[str] = []
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return [f"syntax_error: {exc}"]

    has_factor_meta = False
    build_factor_node: ast.FunctionDef | None = None
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "FACTOR_META":
                    has_factor_meta = True
        elif isinstance(node, ast.FunctionDef) and node.name == "build_factor":
            build_factor_node = node

    if not has_factor_meta:
        errors.append("未找到 FACTOR_META 定义")
    if build_factor_node is None:
        errors.append("未找到 build_factor(df) 函数")
    elif len(build_factor_node.args.args) < 1:
        errors.append("build_factor 必须至少接收一个 df 参数")
    return errors
