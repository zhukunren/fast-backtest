from __future__ import annotations

from pathlib import Path


def get_repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def get_output_root(*, repo_root: Path | None = None) -> Path:
    root = Path(repo_root) if repo_root is not None else get_repo_root()
    return root / "output"


def get_strategy_library_root(*, repo_root: Path | None = None) -> Path:
    return get_output_root(repo_root=repo_root) / "library"


__all__ = [
    "get_output_root",
    "get_repo_root",
    "get_strategy_library_root",
]
