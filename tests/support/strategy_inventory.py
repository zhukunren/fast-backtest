"""Current catalog owners; source trust is a separate execution policy."""

from __future__ import annotations

from pathlib import Path


def active_web_strategy_names(root: Path) -> set[str]:
    """Match config-owned catalog discovery, including malformed active entries.

    Keep owners whose source is missing: their contract tests must fail. A stale
    trusted-source hash alone does not keep a removed owner in the catalog.
    """
    library_root = root / "strategy_library" / "published"
    if not library_root.is_dir():
        return set()
    return {
        directory.name
        for directory in sorted(library_root.iterdir(), key=lambda path: path.name.casefold())
        if directory.is_dir() and not directory.name.startswith(("_", ".")) and (directory / "config.ini").is_file()
    }
