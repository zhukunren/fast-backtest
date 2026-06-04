from __future__ import annotations

from pathlib import Path


_FAMILY_DIRS: dict[str, tuple[str, ...]] = {
    "builtin": ("builtin",),
    "generated": ("generated",),
    "validated": ("validated",),
    "custom": ("custom",),
}


def get_strategies_root(*, repo_root: Path | None = None) -> Path:
    base = Path(repo_root) if repo_root is not None else Path(__file__).resolve().parent.parent
    return base / "strategies"


def get_strategy_library_root(*, repo_root: Path | None = None) -> Path:
    base = Path(repo_root) if repo_root is not None else Path(__file__).resolve().parent.parent
    return base / "strategy_library"


def get_family_root(family: str, *, repo_root: Path | None = None) -> Path:
    library_root = get_strategy_library_root(repo_root=repo_root)
    parts = _FAMILY_DIRS.get(str(family).strip())
    if parts is None:
        return library_root / family
    return library_root.joinpath(*parts)


def get_module_file(module: str, *, repo_root: Path | None = None) -> Path | None:
    module = str(module or "").strip()
    if not module:
        return None

    parts = module.split(".")
    if len(parts) >= 3 and parts[0] == "strategy_library":
        family = parts[1]
        family_root = get_family_root(family, repo_root=repo_root)
        candidate = family_root.joinpath(*parts[2:]).with_suffix(".py")
        if candidate.is_file():
            return candidate

    base = Path(repo_root) if repo_root is not None else Path(__file__).resolve().parent.parent
    candidate = base.joinpath(*parts).with_suffix(".py")
    return candidate if candidate.is_file() else None
