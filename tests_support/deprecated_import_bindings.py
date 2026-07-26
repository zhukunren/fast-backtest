from __future__ import annotations

import ast
from dataclasses import dataclass


Binding = tuple[str, str]


@dataclass
class Bindings:
    values: dict[str, Binding]
    store_strings: bool

    def clone(self, *, store_strings: bool | None = None) -> Bindings:
        return Bindings(
            values=dict(self.values),
            store_strings=self.store_strings if store_strings is None else store_strings,
        )


def literal_string(node: ast.AST | None, bindings: Bindings) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        binding = bindings.values.get(node.id)
        return binding[1] if binding and binding[0] == "string" else None
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = literal_string(node.left, bindings)
        right = literal_string(node.right, bindings)
        if left is not None and right is not None:
            return left + right
    if isinstance(node, ast.JoinedStr):
        values = [literal_string(value, bindings) for value in node.values]
        if all(value is not None for value in values):
            return "".join(value for value in values if value is not None)
    if isinstance(node, ast.FormattedValue) and node.conversion == -1 and node.format_spec is None:
        return literal_string(node.value, bindings)
    return None


def call_argument(node: ast.Call, *, position: int, keyword: str) -> ast.AST | None:
    if len(node.args) > position:
        return node.args[position]
    for item in node.keywords:
        if item.arg == keyword:
            return item.value
    return None


def expression_binding(node: ast.AST | None, bindings: Bindings) -> Binding | None:
    literal = literal_string(node, bindings)
    if literal is not None:
        return ("string", literal)
    if isinstance(node, ast.Name):
        return bindings.values.get(node.id)
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        owner = bindings.values.get(node.value.id)
        if owner and owner[0] == "importlib" and node.attr == "import_module":
            return ("import_module", "")
        if owner and owner[0] == "builtins" and node.attr == "__import__":
            return ("builtin_import", "")
    return None


def bind_import(node: ast.Import | ast.ImportFrom, bindings: Bindings) -> None:
    if isinstance(node, ast.Import):
        for alias in node.names:
            bound_name = alias.asname or alias.name.split(".", 1)[0]
            bindings.values.pop(bound_name, None)
            if alias.name == "importlib":
                bindings.values[bound_name] = ("importlib", "")
            elif alias.name.startswith("importlib.") and alias.asname is None:
                bindings.values["importlib"] = ("importlib", "")
            elif alias.name == "builtins":
                bindings.values[bound_name] = ("builtins", "")
        return

    for alias in node.names:
        if alias.name == "*":
            continue
        bound_name = alias.asname or alias.name
        bindings.values.pop(bound_name, None)
        if node.level == 0 and node.module == "importlib" and alias.name == "import_module":
            bindings.values[bound_name] = ("import_module", "")
        elif node.level == 0 and node.module == "builtins" and alias.name == "__import__":
            bindings.values[bound_name] = ("builtin_import", "")


def target_names(target: ast.AST) -> set[str]:
    return {node.id for node in ast.walk(target) if isinstance(node, ast.Name)}


def argument_names(arguments: ast.arguments) -> set[str]:
    names = {argument.arg for argument in (*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs)}
    if arguments.vararg is not None:
        names.add(arguments.vararg.arg)
    if arguments.kwarg is not None:
        names.add(arguments.kwarg.arg)
    return names
