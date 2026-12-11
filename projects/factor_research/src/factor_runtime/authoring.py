"""Small, deterministic factor authoring facade used by the candidate CLI."""

from __future__ import annotations

import ast
import hashlib
import importlib
import importlib.util
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

from core import package_source_path
from quant_runtime.exceptions import ContractError

FORBIDDEN_SOURCE_PATTERNS = (
    re.compile(r"\.shift\s*\(\s*-\d"),
    re.compile(r"\.pct_change\s*\(\s*-\d"),
    re.compile(r"center\s*=\s*True"),
    re.compile(r"\.(?:bfill|backfill)\s*\("),
)


@dataclass(frozen=True, slots=True)
class AuthoringCheck:
    status: str
    diagnostics: tuple[str, ...]
    source_path: str = ""

    @property
    def valid(self) -> bool:
        return self.status == "Passed"


def factor_template_directory(repo_root: Path) -> Path:
    project_templates = repo_root / "projects/factor_research/src/factor_library/templates"
    if project_templates.is_dir():
        return project_templates
    return repo_root / "factor_library/templates"


def resolve_template_path(path: Path, *, repo_root: Path) -> Path:
    resolved = path.resolve()
    legacy_root = (repo_root / "factor_library").resolve()
    if not resolved.is_file() and resolved.is_relative_to(legacy_root):
        return package_source_path(repo_root, resolved.relative_to(repo_root.resolve())).resolve()
    return resolved


def resolve_module_path(module: str, *, repo_root: Path) -> Path:
    raw = str(module).strip()
    candidate = Path(raw)
    if candidate.suffix.casefold() == ".py" or "/" in raw or "\\" in raw:
        resolved = candidate if candidate.is_absolute() else repo_root / candidate
    else:
        resolved = package_source_path(repo_root, Path(*raw.split(".")).with_suffix(".py"))
    resolved = resolve_template_path(resolved, repo_root=repo_root)
    if not resolved.is_file():
        raise FileNotFoundError(f"factor module not found: {module}")
    return resolved


def check_factor_source(module: str, *, repo_root: Path) -> AuthoringCheck:
    path = resolve_module_path(module, repo_root=repo_root)
    source = path.read_text(encoding="utf-8")
    diagnostics: list[str] = []
    try:
        ast.parse(source, filename=str(path))
    except SyntaxError as exc:
        return AuthoringCheck("Invalid", (f"syntax: {exc}",), str(path))
    for pattern in FORBIDDEN_SOURCE_PATTERNS:
        if pattern.search(source):
            diagnostics.append(f"forbidden non-causal source pattern: {pattern.pattern}")
    if "FACTOR_FACTORY" not in source and "build_factor" not in source:
        diagnostics.append("module must expose FACTOR_FACTORY or build_factor")
    return AuthoringCheck("Invalid" if diagnostics else "Passed", tuple(diagnostics), str(path))


def load_factor_factory(module: str, *, repo_root: Path) -> Any:
    path = resolve_module_path(module, repo_root=repo_root)
    root = repo_root.resolve()
    anchor = root if path.is_relative_to(root) else path.parent
    namespace = "_codex_factor_" + hashlib.sha256(str(anchor).encode("utf-8")).hexdigest()
    if namespace not in sys.modules:
        package = ModuleType(namespace)
        package.__path__ = [str(anchor)]
        package.__package__ = namespace
        sys.modules[namespace] = package
    parts = path.relative_to(anchor).with_suffix("").parts
    module_name = ".".join((namespace, *parts))
    parent_name = module_name.rpartition(".")[0]
    importlib.import_module(parent_name)
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot create factor module spec: {path}")
    imported = importlib.util.module_from_spec(spec)
    added_root = str(root) not in sys.path
    if added_root:
        sys.path.insert(0, str(root))
    previous = sys.modules.get(module_name)
    sys.modules[module_name] = imported
    try:
        # Read source directly: timestamp-based pyc reuse can hide a same-size edit.
        exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"), imported.__dict__)
    except BaseException:
        if previous is None:
            sys.modules.pop(module_name, None)
        else:
            sys.modules[module_name] = previous
        raise
    finally:
        if added_root:
            sys.path.remove(str(root))
    factory = getattr(imported, "FACTOR_FACTORY", None) or getattr(imported, "build_factor", None)
    if not callable(factory):
        raise ContractError(f"factor module {module} has no callable FACTOR_FACTORY/build_factor")
    return factory, path, imported


def invoke_factor_factory(module: str, *, repo_root: Path) -> tuple[Any, Path, Any]:
    factory, path, imported = load_factor_factory(module, repo_root=repo_root)
    result = factory()
    if not isinstance(result, tuple) or len(result) != 2:
        raise ContractError("factor factory must return (FeatureGraph, FactorDefinition)")
    return result[0], path, result[1]


__all__ = [
    "AuthoringCheck",
    "FORBIDDEN_SOURCE_PATTERNS",
    "check_factor_source",
    "factor_template_directory",
    "invoke_factor_factory",
    "load_factor_factory",
    "resolve_module_path",
    "resolve_template_path",
]
