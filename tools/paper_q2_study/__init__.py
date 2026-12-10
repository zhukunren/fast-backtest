"""Current-version paper experiments with separate pilot and formal evidence."""

from pathlib import Path as _Path

__path__.append(str(_Path(__file__).resolve().parents[2] / "research" / "paper_q2_study"))


def recorded_source_name(path: _Path, root: _Path) -> str:
    """Keep source identifiers stable in frozen paper protocols and receipts."""
    relative = path.relative_to(root)
    if relative.parts[:2] == ("research", "paper_q2_study"):
        relative = _Path("tools", *relative.parts[1:])
    return relative.as_posix()


def recorded_source_path(root: _Path, name: str) -> _Path:
    """Locate the recorded source in a checkout or a portable review bundle."""
    relative = _Path(name)
    if relative.parts[:2] == ("tools", "paper_q2_study"):
        source = root / "research" / _Path(*relative.parts[1:])
        if source.is_file():
            return source
    return root / relative
