"""AST inventory builder for the S8 migration matrix."""
from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

try:
    from .strategy_migration_capture_support import (
        _has_strategy_class,
        _repo_relative,
        _resolve_inventory_scope,
    )
except ImportError:
    from strategy_migration_capture_support import (
        _has_strategy_class,
        _repo_relative,
        _resolve_inventory_scope,
    )


DEFAULT_SOURCE_ROOTS = ("web/strategy_library",)


def build_inventory(
    repo_root: Path,
    *,
    source_roots: tuple[str, ...] = DEFAULT_SOURCE_ROOTS,
    run_identity: dict[str, Any] | None = None,
    scope: str | None = None,
    normalize_matrix: Callable[..., dict[str, Any]],
) -> dict[str, Any]:
    repo_root = repo_root.resolve()
    owners: list[dict[str, Any]] = []
    for source_root in source_roots:
        root = (repo_root / source_root).resolve()
        if not root.is_dir():
            raise ValueError(f"source root does not exist: {source_root}")
        paths = sorted(root.rglob("*.py"), key=lambda path: str(path).casefold())
        for path in paths:
            if "__pycache__" in path.parts or not _has_strategy_class(path):
                continue
            owner = _repo_relative(repo_root, path)
            config_path = (
                path.parent / "config.ini"
                if owner.startswith("web/strategy_library/")
                else repo_root / "config" / "config.ini"
            )
            owners.append(
                {
                    "owner": owner,
                    "source_path": owner,
                    "config_path": _repo_relative(repo_root, config_path) if config_path.is_file() else None,
                    "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                    "config_sha256": (
                        hashlib.sha256(config_path.read_bytes()).hexdigest()
                        if config_path.is_file()
                        else None
                    ),
                    "run_identity": {},
                    "migration_status": "pending",
                    "stage_digest": None,
                    "financial_digest": None,
                }
            )
    resolved_scope = _resolve_inventory_scope(source_roots, scope)
    return normalize_matrix(
        {
            "schema_version": 1,
            "kind": "strategy_migration_matrix",
            "scope": resolved_scope,
            "run_identity": run_identity or {},
            "owners": owners,
        },
        strict=False,
    )


__all__ = ["DEFAULT_SOURCE_ROOTS", "build_inventory"]
