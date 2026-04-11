"""Restricted expression evaluator for fixture research."""
from __future__ import annotations

import ast
from typing import Any, Mapping


class UnsafeExpressionError(ValueError):
    """Raised when an expression uses unsupported syntax."""


def _ensure_number(value: Any) -> float:
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, (int, float)):
        return float(value)
    raise UnsafeExpressionError(f"expected numeric value, got {type(value).__name__}")


def _eval_node(node: ast.AST, context: Mapping[str, Any]) -> Any:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body, context)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float, bool)):
            return node.value
        raise UnsafeExpressionError("only numeric and boolean constants are allowed")
    if isinstance(node, ast.Name):
        if node.id not in context:
            raise UnsafeExpressionError(f"unknown field: {node.id}")
        return context[node.id]
    if isinstance(node, ast.UnaryOp):
        operand = _eval_node(node.operand, context)
        if isinstance(node.op, ast.USub):
            return -_ensure_number(operand)
        if isinstance(node.op, ast.UAdd):
            return _ensure_number(operand)
        if isinstance(node.op, ast.Not):
            return not bool(operand)
        raise UnsafeExpressionError(f"unsupported unary op: {type(node.op).__name__}")
    if isinstance(node, ast.BinOp):
        left = _ensure_number(_eval_node(node.left, context))
        right = _ensure_number(_eval_node(node.right, context))
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right
        raise UnsafeExpressionError(f"unsupported binary op: {type(node.op).__name__}")
    if isinstance(node, ast.BoolOp):
        values = [_eval_node(value, context) for value in node.values]
        if isinstance(node.op, ast.And):
            return all(bool(value) for value in values)
        if isinstance(node.op, ast.Or):
            return any(bool(value) for value in values)
        raise UnsafeExpressionError(f"unsupported bool op: {type(node.op).__name__}")
    if isinstance(node, ast.Compare):
        left = _eval_node(node.left, context)
        current = left
        for op, comparator in zip(node.ops, node.comparators):
            right = _eval_node(comparator, context)
            if isinstance(op, ast.Gt):
                ok = current > right
            elif isinstance(op, ast.GtE):
                ok = current >= right
            elif isinstance(op, ast.Lt):
                ok = current < right
            elif isinstance(op, ast.LtE):
                ok = current <= right
            elif isinstance(op, ast.Eq):
                ok = current == right
            elif isinstance(op, ast.NotEq):
                ok = current != right
            else:
                raise UnsafeExpressionError(f"unsupported compare op: {type(op).__name__}")
            if not ok:
                return False
            current = right
        return True
    raise UnsafeExpressionError(f"unsupported syntax: {type(node).__name__}")


def evaluate_expression(expression: str, context: Mapping[str, Any]) -> Any:
    parsed = ast.parse(str(expression or "").strip(), mode="eval")
    return _eval_node(parsed, context)
