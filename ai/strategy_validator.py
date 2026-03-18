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
    """静态检查策略结构，返回错误列表。空列表表示通过。

    支持两种风格:
      1. 类式: class Strategy(BaseStrategy) + STRATEGY_META + trade_function
      2. 函数式: module-level STRATEGY_META + module-level trade_function
    """
    errors: List[str] = []
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return [f"syntax_error: {e}"]

    strategy_classes: list[ast.ClassDef] = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and any(_is_base_strategy(b) for b in node.bases):
            strategy_classes.append(node)

    if strategy_classes:
        return _validate_class_style(strategy_classes[0])

    # Fallback: function-style template validation
    return _validate_function_style(tree)


def _validate_class_style(cls: ast.ClassDef) -> List[str]:
    """Validate class-based strategy."""
    errors: List[str] = []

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
                        return None
        return None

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


def _validate_function_style(tree: ast.Module) -> List[str]:
    """Validate function-style template strategy."""
    errors: List[str] = []

    has_trade_function = False
    has_strategy_meta = False

    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "trade_function":
            has_trade_function = True
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "STRATEGY_META":
                    has_strategy_meta = True

    if not has_trade_function:
        errors.append("未找到 trade_function 函数")
    if not has_strategy_meta:
        errors.append("未找到 STRATEGY_META 定义")

    return errors
