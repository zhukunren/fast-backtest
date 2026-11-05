"""Resolve literal metadata fragments without executing candidate Python."""

from __future__ import annotations

import ast
from collections.abc import Iterable, Mapping


def literal_value(node: ast.AST, bindings: Mapping[str, object]) -> object:
    if isinstance(node, ast.Name):
        if node.id not in bindings:
            raise ValueError("unknown literal binding")
        return bindings[node.id]
    if isinstance(node, ast.Dict):
        result = {}
        for key, value in zip(node.keys, node.values, strict=True):
            if key is None:
                expanded = literal_value(value, bindings)
                if not isinstance(expanded, dict):
                    raise ValueError("dictionary expansion requires a literal mapping")
                result.update(expanded)
            else:
                result[literal_value(key, bindings)] = literal_value(value, bindings)
        return result
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        items = [literal_value(item, bindings) for item in node.elts]
        return tuple(items) if isinstance(node, ast.Tuple) else set(items) if isinstance(node, ast.Set) else items
    # Calls, attribute access, comprehensions and arbitrary expressions remain
    # unsupported. ast.literal_eval never invokes strategy code.
    return ast.literal_eval(node)


def literal_bindings(
    nodes: Iterable[ast.AST], *, initial: Mapping[str, object] | None = None, before: ast.AST | None = None
) -> dict:
    bindings = dict(initial or {})
    for node in nodes:
        if node is before:
            break
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        if node.value is before:
            break
        targets = node.targets if isinstance(node, ast.Assign) else (node.target,)
        names = [target.id for target in targets if isinstance(target, ast.Name)]
        try:
            value = literal_value(node.value, bindings)
        except (ValueError, TypeError, KeyError, RecursionError):
            for name in names:
                bindings.pop(name, None)
        else:
            for name in names:
                bindings[name] = value
    return bindings


def strategy_metadata(tree: ast.AST) -> tuple[str, dict]:
    """Resolve the Strategy class's metadata, with the conventional module fallback."""
    module_nodes = list(getattr(tree, "body", ()))
    owners = [node for node in module_nodes if isinstance(node, ast.ClassDef) and node.name == "Strategy"]
    groups = [(owner.body, literal_bindings(module_nodes, before=owner)) for owner in owners] + [(module_nodes, {})]
    for nodes, initial in groups:
        declarations = []
        for node in nodes:
            if isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == "STRATEGY_META" for target in node.targets
            ):
                declarations.append(node.value)
            elif (
                isinstance(node, ast.AnnAssign)
                and isinstance(node.target, ast.Name)
                and node.target.id == "STRATEGY_META"
            ):
                declarations.append(node.value)
        if not declarations:
            continue
        if len(declarations) != 1 or declarations[0] is None:
            return "nonliteral", {}
        try:
            value = literal_value(declarations[0], literal_bindings(nodes, initial=initial, before=declarations[0]))
        except (ValueError, TypeError, KeyError, RecursionError):
            return "nonliteral", {}
        return ("ok", value) if isinstance(value, dict) else ("nonliteral", {})
    return "missing", {}
