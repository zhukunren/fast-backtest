"""Strategy code static security checks."""

from __future__ import annotations

import ast
from pathlib import Path

_BANNED_IMPORT_ROOTS = {
    "os",
    "sys",
    "subprocess",
    "socket",
    "shutil",
    "pathlib",
    "importlib",
    "ctypes",
    "multiprocessing",
    "threading",
    "requests",
    "urllib",
    "http",
    "builtins",
}
_BANNED_CALL_NAMES = {
    "eval",
    "exec",
    "compile",
    "open",
    "__import__",
    "input",
    "breakpoint",
    "getattr",
    "setattr",
    "delattr",
    "globals",
    "locals",
    "vars",
    "dir",
}
_BANNED_ATTR_CALLS = {
    "os.system",
    "os.popen",
    "os.remove",
    "os.unlink",
    "os.rmdir",
    "shutil.rmtree",
    "subprocess.Popen",
    "subprocess.run",
    "subprocess.call",
    "subprocess.check_call",
    "subprocess.check_output",
}
_BANNED_NAME_IDS = {
    "__builtins__",
}
_BANNED_ATTR_NAMES = {
    "__builtins__",
    "__class__",
    "__bases__",
    "__base__",
    "__mro__",
    "__subclasses__",
    "__getattribute__",
    "__globals__",
    "__dict__",
    "__code__",
    "__closure__",
}


def _get_attr_chain(node: ast.AST) -> str:
    parts: list[str] = []
    cur = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
    return ".".join(reversed(parts))


def validate_strategy_code_security(code: str, *, source: str = "<strategy>") -> None:
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise ValueError(f"strategy_syntax_invalid: {source}: {exc}") from None

    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            if node.id in _BANNED_NAME_IDS or node.id.startswith("__"):
                raise ValueError(f"strategy_unsafe_name: {node.id}")
        elif isinstance(node, ast.Attribute):
            if node.attr in _BANNED_ATTR_NAMES or node.attr.startswith("__"):
                raise ValueError(f"strategy_unsafe_attr: {node.attr}")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root in _BANNED_IMPORT_ROOTS:
                    raise ValueError(f"strategy_unsafe_import: {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            module_name = str(node.module or "")
            root = module_name.split(".")[0] if module_name else ""
            if root in _BANNED_IMPORT_ROOTS:
                raise ValueError(f"strategy_unsafe_import: {module_name}")
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                if node.func.id in _BANNED_CALL_NAMES:
                    raise ValueError(f"strategy_unsafe_call: {node.func.id}")
            elif isinstance(node.func, ast.Attribute):
                chain = _get_attr_chain(node.func)
                if chain in _BANNED_ATTR_CALLS:
                    raise ValueError(f"strategy_unsafe_call: {chain}")


def validate_strategy_path_security(path: Path) -> None:
    p = Path(path).resolve()
    code = p.read_text(encoding="utf-8")
    validate_strategy_code_security(code, source=str(p))
