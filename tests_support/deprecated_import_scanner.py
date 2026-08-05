from __future__ import annotations

import ast
import importlib.util
from pathlib import Path
import subprocess

from tests_support.deprecated_import_bindings import (
    Bindings as _Bindings,
    argument_names as _argument_names,
    bind_import as _bind_import,
    call_argument as _call_argument,
    expression_binding as _expression_binding,
    literal_string as _literal_string,
    target_names as _target_names,
)


ROOT = Path(__file__).resolve().parents[1]

DEPRECATED_IMPORT_PREFIXES = (
    "integrations.agent_runtime",
    "integrations.openclaw",
)
COMPATIBILITY_SOURCE_PREFIXES = {
    ("integrations", "agent_runtime"),
    ("integrations", "openclaw"),
}
NON_PRODUCT_PATH_PARTS = frozenset({"tests", "tests_support"})


def matches_deprecated_prefix(module: str) -> bool:
    return any(module == prefix or module.startswith(f"{prefix}.") for prefix in DEPRECATED_IMPORT_PREFIXES)


def _resolve_dynamic_import(module: str, package: str | None) -> str:
    if not module.startswith("."):
        return module
    if not package:
        return module
    try:
        return importlib.util.resolve_name(module, package)
    except (ImportError, ValueError):
        return module


def _source_module_names(path: Path, *, root: Path) -> tuple[str, str]:
    relative = path.relative_to(root).with_suffix("")
    parts = list(relative.parts)
    is_package = bool(parts and parts[-1] == "__init__")
    if is_package:
        parts.pop()
    module = ".".join(parts)
    package_parts = parts if is_package else parts[:-1]
    return module, ".".join(package_parts)


def _dynamic_package_argument(
    node: ast.Call,
    *,
    path: Path,
    root: Path,
    bindings: _Bindings,
) -> str | None:
    argument = _call_argument(node, position=1, keyword="package")
    literal = _literal_string(argument, bindings)
    if literal is not None:
        return literal
    module_name, package_name = _source_module_names(path, root=root)
    if isinstance(argument, ast.Name) and argument.id == "__package__":
        return package_name
    if isinstance(argument, ast.Name) and argument.id == "__name__":
        return module_name
    return None


def _import_from_modules(node: ast.ImportFrom, *, path: Path, root: Path) -> set[str]:
    if node.level:
        package_parts = list(path.relative_to(root).parent.parts)
        keep_parts = max(0, len(package_parts) - node.level + 1)
        base_parts = package_parts[:keep_parts]
        if node.module:
            base_parts.extend(node.module.split("."))
        base_module = ".".join(base_parts)
    else:
        base_module = node.module or ""
    modules = {base_module} if base_module else set()
    modules.update(
        f"{base_module}.{alias.name}" if base_module else alias.name
        for alias in node.names
        if alias.name != "*"
    )
    return modules


class _LocalNameCollector(ast.NodeVisitor):
    def __init__(self) -> None:
        self.names: set[str] = set()
        self.external: set[str] = set()

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            self.names.add(node.id)

    def visit_Import(self, node: ast.Import) -> None:
        self.names.update(alias.asname or alias.name.split(".", 1)[0] for alias in node.names)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        self.names.update(alias.asname or alias.name for alias in node.names if alias.name != "*")

    def visit_Global(self, node: ast.Global) -> None:
        self.external.update(node.names)

    def visit_Nonlocal(self, node: ast.Nonlocal) -> None:
        self.external.update(node.names)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self.names.add(node.name)

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.names.add(node.name)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        if node.name:
            self.names.add(node.name)
        self.generic_visit(node)

    def visit_Lambda(self, node: ast.Lambda) -> None:
        return None


def _local_names(statements: list[ast.stmt]) -> set[str]:
    collector = _LocalNameCollector()
    for statement in statements:
        collector.visit(statement)
    return collector.names - collector.external


def _record_dynamic_call(
    node: ast.Call,
    *,
    bindings: _Bindings,
    modules: set[str],
    path: Path,
    root: Path,
) -> None:
    binding = _expression_binding(node.func, bindings)
    if binding is None or binding[0] not in {"import_module", "builtin_import"}:
        return
    module = _literal_string(_call_argument(node, position=0, keyword="name"), bindings)
    if module is None:
        return
    package = None
    if binding[0] == "import_module":
        package = _dynamic_package_argument(node, path=path, root=root, bindings=bindings)
    modules.add(_resolve_dynamic_import(module, package))


class _ExpressionScanner(ast.NodeVisitor):
    def __init__(self, *, bindings: _Bindings, modules: set[str], path: Path, root: Path) -> None:
        self.bindings = bindings
        self.modules = modules
        self.path = path
        self.root = root

    def visit_Call(self, node: ast.Call) -> None:
        _record_dynamic_call(
            node,
            bindings=self.bindings,
            modules=self.modules,
            path=self.path,
            root=self.root,
        )
        self.generic_visit(node)

    def visit_Lambda(self, node: ast.Lambda) -> None:
        child = self.bindings.clone(store_strings=False)
        for name in _argument_names(node.args):
            child.values.pop(name, None)
        _ExpressionScanner(
            bindings=child,
            modules=self.modules,
            path=self.path,
            root=self.root,
        ).visit(node.body)

    def _visit_comprehension(
        self,
        generators: list[ast.comprehension],
        values: tuple[ast.expr, ...],
    ) -> None:
        child = self.bindings.clone(store_strings=False)
        scanner = _ExpressionScanner(
            bindings=child,
            modules=self.modules,
            path=self.path,
            root=self.root,
        )
        for generator in generators:
            scanner.visit(generator.iter)
            for name in _target_names(generator.target):
                child.values.pop(name, None)
            for condition in generator.ifs:
                scanner.visit(condition)
        for value in values:
            scanner.visit(value)

    def visit_ListComp(self, node: ast.ListComp) -> None:
        self._visit_comprehension(node.generators, (node.elt,))

    visit_SetComp = visit_ListComp
    visit_GeneratorExp = visit_ListComp

    def visit_DictComp(self, node: ast.DictComp) -> None:
        self._visit_comprehension(node.generators, (node.key, node.value))


def _scan_expression(
    node: ast.AST | None,
    *,
    bindings: _Bindings,
    modules: set[str],
    path: Path,
    root: Path,
) -> None:
    if node is not None:
        _ExpressionScanner(bindings=bindings, modules=modules, path=path, root=root).visit(node)


def _assign_binding(target: ast.AST, value: ast.AST | None, bindings: _Bindings) -> None:
    names = _target_names(target)
    for name in names:
        bindings.values.pop(name, None)
    if not isinstance(target, ast.Name):
        return
    binding = _expression_binding(value, bindings)
    if binding is not None and (binding[0] != "string" or bindings.store_strings):
        bindings.values[target.id] = binding


def _merge_bindings(target: _Bindings, branches: list[_Bindings]) -> None:
    if not branches:
        return
    target.values = {
        name: binding
        for name, binding in branches[0].values.items()
        if all(branch.values.get(name) == binding for branch in branches[1:])
    }


def _scan_function(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    *,
    bindings: _Bindings,
    modules: set[str],
    path: Path,
    root: Path,
) -> None:
    for expression in (*node.decorator_list, *node.args.defaults, *node.args.kw_defaults):
        _scan_expression(expression, bindings=bindings, modules=modules, path=path, root=root)
    child = bindings.clone(store_strings=False)
    for name in _local_names(node.body) | _argument_names(node.args):
        child.values.pop(name, None)
    _scan_statements(node.body, bindings=child, modules=modules, path=path, root=root)


def _scan_assignment_statement(
    node: ast.stmt,
    *,
    bindings: _Bindings,
    modules: set[str],
    path: Path,
    root: Path,
) -> bool:
    if isinstance(node, (ast.Assign, ast.AnnAssign)):
        value = node.value
        _scan_expression(value, bindings=bindings, modules=modules, path=path, root=root)
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        for target in targets:
            _assign_binding(target, value, bindings)
        return True
    if isinstance(node, ast.AugAssign):
        _scan_expression(node.value, bindings=bindings, modules=modules, path=path, root=root)
        for name in _target_names(node.target):
            bindings.values.pop(name, None)
        return True
    return False


def _scan_definition_statement(
    node: ast.stmt,
    *,
    bindings: _Bindings,
    modules: set[str],
    path: Path,
    root: Path,
) -> bool:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        _scan_function(node, bindings=bindings, modules=modules, path=path, root=root)
        bindings.values.pop(node.name, None)
        return True
    if not isinstance(node, ast.ClassDef):
        return False
    for expression in (*node.decorator_list, *node.bases, *(item.value for item in node.keywords)):
        _scan_expression(expression, bindings=bindings, modules=modules, path=path, root=root)
    child = bindings.clone(store_strings=False)
    _scan_statements(node.body, bindings=child, modules=modules, path=path, root=root)
    bindings.values.pop(node.name, None)
    return True


def _scan_conditional_or_loop(
    node: ast.stmt,
    *,
    bindings: _Bindings,
    modules: set[str],
    path: Path,
    root: Path,
) -> bool:
    if isinstance(node, ast.If):
        _scan_expression(node.test, bindings=bindings, modules=modules, path=path, root=root)
        body = bindings.clone()
        other = bindings.clone()
        _scan_statements(node.body, bindings=body, modules=modules, path=path, root=root)
        _scan_statements(node.orelse, bindings=other, modules=modules, path=path, root=root)
        _merge_bindings(bindings, [body, other])
        return True
    if not isinstance(node, (ast.For, ast.AsyncFor, ast.While)):
        return False
    expression = node.test if isinstance(node, ast.While) else node.iter
    _scan_expression(expression, bindings=bindings, modules=modules, path=path, root=root)
    child = bindings.clone()
    if not isinstance(node, ast.While):
        for name in _target_names(node.target):
            child.values.pop(name, None)
    _scan_statements(node.body, bindings=child, modules=modules, path=path, root=root)
    _scan_statements(node.orelse, bindings=bindings.clone(), modules=modules, path=path, root=root)
    return True


def _scan_context_or_exception(
    node: ast.stmt,
    *,
    bindings: _Bindings,
    modules: set[str],
    path: Path,
    root: Path,
) -> bool:
    if isinstance(node, (ast.With, ast.AsyncWith)):
        for item in node.items:
            _scan_expression(item.context_expr, bindings=bindings, modules=modules, path=path, root=root)
            if item.optional_vars is not None:
                for name in _target_names(item.optional_vars):
                    bindings.values.pop(name, None)
        _scan_statements(node.body, bindings=bindings, modules=modules, path=path, root=root)
        return True
    if not isinstance(node, (ast.Try, ast.TryStar)):
        return False
    for block in (node.body, node.orelse, node.finalbody):
        _scan_statements(block, bindings=bindings.clone(), modules=modules, path=path, root=root)
    for handler in node.handlers:
        child = bindings.clone()
        _scan_expression(handler.type, bindings=child, modules=modules, path=path, root=root)
        if handler.name:
            child.values.pop(handler.name, None)
        _scan_statements(handler.body, bindings=child, modules=modules, path=path, root=root)
    return True


def _scan_statements(
    statements: list[ast.stmt],
    *,
    bindings: _Bindings,
    modules: set[str],
    path: Path,
    root: Path,
) -> None:
    for node in statements:
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
            _bind_import(node, bindings)
        elif isinstance(node, ast.ImportFrom):
            modules.update(_import_from_modules(node, path=path, root=root))
            _bind_import(node, bindings)
        elif _scan_assignment_statement(
            node, bindings=bindings, modules=modules, path=path, root=root
        ):
            continue
        elif _scan_definition_statement(
            node, bindings=bindings, modules=modules, path=path, root=root
        ):
            continue
        elif _scan_conditional_or_loop(
            node, bindings=bindings, modules=modules, path=path, root=root
        ):
            continue
        elif _scan_context_or_exception(
            node, bindings=bindings, modules=modules, path=path, root=root
        ):
            continue
        else:
            for child in ast.iter_child_nodes(node):
                if isinstance(child, ast.expr):
                    _scan_expression(child, bindings=bindings, modules=modules, path=path, root=root)


def imported_modules(path: Path, *, root: Path = ROOT) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    bindings = _Bindings(values={"__import__": ("builtin_import", "")}, store_strings=True)
    modules: set[str] = set()
    _scan_statements(tree.body, bindings=bindings, modules=modules, path=path, root=root)
    return modules


def is_product_python_path(path: Path) -> bool:
    folded_parts = tuple(part.casefold() for part in path.parts)
    if path.suffix.casefold() != ".py":
        return False
    if path.name.casefold() == "conftest.py":
        return False
    if any(part in NON_PRODUCT_PATH_PARTS for part in folded_parts):
        return False
    return tuple(folded_parts[:2]) not in COMPATIBILITY_SOURCE_PREFIXES


def tracked_product_python_files() -> list[Path]:
    completed = subprocess.run(
        ["git", "ls-files", "-z", "--", "*.py"],
        cwd=str(ROOT),
        capture_output=True,
        check=True,
    )
    relative_paths = [
        Path(item.decode("utf-8", errors="surrogateescape"))
        for item in completed.stdout.split(b"\0")
        if item
    ]
    product_paths = [
        path
        for path in relative_paths
        if is_product_python_path(path) and (ROOT / path).is_file()
    ]
    return [ROOT / path for path in sorted(product_paths, key=lambda item: str(item).casefold())]


def compatibility_module_names() -> tuple[str, ...]:
    central_module = ROOT / "integrations" / "deprecated_compatibility.py"
    paths = [central_module] if central_module.is_file() else []
    for dirname in ("agent_runtime", "openclaw"):
        discovered = (ROOT / "integrations" / dirname).rglob("*.py")
        paths.extend(sorted(discovered, key=lambda item: str(item).casefold()))
    modules: set[str] = set()
    for path in paths:
        parts = list(path.relative_to(ROOT).with_suffix("").parts)
        if parts[-1] == "__init__":
            parts.pop()
        modules.add(".".join(parts))
    return tuple(sorted(modules, key=str.casefold))
