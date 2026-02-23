from __future__ import annotations

import ast
from typing import List


def _is_base_strategy(base: ast.expr) -> bool:
    if isinstance(base, ast.Name):
        return base.id == "BaseStrategy"
    if isinstance(base, ast.Attribute):
        return base.attr == "BaseStrategy"
    return False


def validate_strategy_structure(code: str) -> List[str]:
    """静态检查策略结构，返回错误列表。空列表表示通过。"""
    errors: List[str] = []
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return [f"syntax_error: {e}"]

    strategy_classes: list[ast.ClassDef] = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and any(_is_base_strategy(b) for b in node.bases):
            strategy_classes.append(node)

    if not strategy_classes:
        errors.append("未找到继承 BaseStrategy 的策略类")
        return errors

    def _has_trade_function(cls: ast.ClassDef) -> bool:
        for item in cls.body:
            if isinstance(item, ast.FunctionDef) and item.name == "trade_function":
                return True
        return False

    def _strategy_meta_keys(cls: ast.ClassDef) -> list[str] | None:
        for item in cls.body:
            if isinstance(item, ast.Assign):
                for target in item.targets:
                    if isinstance(target, ast.Name) and target.id == "STRATEGY_META":
                        if isinstance(item.value, ast.Dict):
                            keys = []
                            for key in item.value.keys:
                                if isinstance(key, ast.Constant) and isinstance(key.value, str):
                                    keys.append(key.value)
                            return keys
                        return None
            if isinstance(item, ast.AnnAssign):
                target = item.target
                if isinstance(target, ast.Name) and target.id == "STRATEGY_META":
                    if isinstance(item.value, ast.Dict):
                        keys = []
                        for key in item.value.keys:
                            if isinstance(key, ast.Constant) and isinstance(key.value, str):
                                keys.append(key.value)
                        return keys
                    return None
        return None

    # 仅检查第一个策略类
    cls = strategy_classes[0]
    if not _has_trade_function(cls):
        errors.append("策略类缺少 trade_function 方法")

    keys = _strategy_meta_keys(cls)
    if keys is None:
        errors.append("策略类缺少 STRATEGY_META 字段或无法静态解析")
    else:
        required = {"sort_spec", "portfolio_num_j", "portfolio_num_i"}
        missing = required - set(keys)
        if missing:
            errors.append(f"STRATEGY_META 缺少必填字段: {sorted(missing)}")

    return errors
