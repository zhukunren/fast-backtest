"""Small, deterministic factor authoring facade used by the candidate CLI."""
from __future__ import annotations

import ast
import importlib
import re
from dataclasses import dataclass
from pathlib import Path
import sys
from typing import Any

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


def resolve_module_path(module: str, *, repo_root: Path) -> Path:
    raw = str(module).strip()
    candidate = Path(raw)
    if candidate.suffix.casefold() == ".py" or "/" in raw or "\\" in raw:
        resolved = candidate if candidate.is_absolute() else repo_root / candidate
    else:
        resolved = repo_root.joinpath(*raw.split(".")).with_suffix(".py")
    resolved = resolved.resolve()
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
    relative = path.relative_to(repo_root.resolve()).with_suffix("")
    module_name = ".".join(relative.parts)
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    imported = importlib.import_module(module_name)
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
    "invoke_factor_factory",
    "load_factor_factory",
    "resolve_module_path",
]
