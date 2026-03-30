from __future__ import annotations

from pathlib import Path


_FAMILY_REAL_DIRS: dict[str, tuple[str, ...]] = {
    "builtin": ("catalog", "builtin"),
    "generated": ("catalog", "generated"),
    "qualified": ("catalog", "qualified"),
    "custom": ("custom",),
    "templates": ("templates",),
}


def get_strategies_root(*, repo_root: Path | None = None) -> Path:
    base = Path(repo_root) if repo_root is not None else Path(__file__).resolve().parent.parent
    return base / "strategies"


def get_family_root(family: str, *, repo_root: Path | None = None) -> Path:
    strategies_root = get_strategies_root(repo_root=repo_root)
    parts = _FAMILY_REAL_DIRS.get(str(family).strip())
    if parts is None:
        return strategies_root / family
    return strategies_root.joinpath(*parts)


def get_module_file(module: str, *, repo_root: Path | None = None) -> Path | None:
    module = str(module or "").strip()
    if not module:
        return None

    parts = module.split(".")
    if len(parts) >= 3 and parts[0] == "strategies":
        family = parts[1]
        family_root = get_family_root(family, repo_root=repo_root)
        candidate = family_root.joinpath(*parts[2:]).with_suffix(".py")
        if candidate.is_file():
            return candidate

    base = Path(repo_root) if repo_root is not None else Path(__file__).resolve().parent.parent
    candidate = base.joinpath(*parts).with_suffix(".py")
    return candidate if candidate.is_file() else None
