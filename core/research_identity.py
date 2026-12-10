from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
from typing import Any, Mapping


def _json_safe(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, Mapping):
        return {
            str(key): _json_safe(item) for key, item in sorted(value.items(), key=lambda item: str(item[0]).casefold())
        }
    if isinstance(value, (set, frozenset)):
        return [_json_safe(item) for item in sorted(value, key=lambda item: repr(item).casefold())]
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return value


def stable_hash(payload: Any) -> str:
    text = json.dumps(_json_safe(payload), ensure_ascii=True, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: str | Path) -> str:
    resolved = Path(path).resolve()
    sha = hashlib.sha256()
    with resolved.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            sha.update(chunk)
    return sha.hexdigest()


def _existing_source(candidate: Path, repo_root: Path) -> Path | None:
    path = candidate.resolve()
    if path.is_file():
        return path
    if path.parent == repo_root.resolve() / "strategy_library" / "generated":
        from core.strategy_catalog import generated_source_path

        archived = generated_source_path(path, repo_root)
        if archived.is_file():
            return archived
    return None


def resolve_strategy_source(module: str, *, repo_root: Path) -> Path | None:
    raw = str(module or "").strip()
    if not raw:
        return None
    path = Path(raw)
    if raw.endswith((".strategy", "/strategy.py", "\\strategy.py")):
        from core.strategy_catalog import published_alias, published_source

        profile = published_alias(raw, repo_root)
        if profile is not None:
            return published_source(profile, library=repo_root / "strategy_library")
    if path.suffix.casefold() == ".py" or "/" in raw or "\\" in raw:
        resolved = path if path.is_absolute() else repo_root / path
        return _existing_source(resolved, repo_root)
    candidate = _existing_source((repo_root / Path(*raw.split("."))).with_suffix(".py"), repo_root)
    if candidate is not None:
        return candidate
    try:
        spec = importlib.util.find_spec(raw)
    except (ImportError, AttributeError, ValueError):
        return None
    origin = getattr(spec, "origin", None)
    if not origin or origin in {"built-in", "frozen"}:
        return None
    resolved = Path(str(origin)).resolve()
    return resolved if resolved.is_file() else None


def strategy_source_identity(module: str, *, repo_root: Path) -> dict[str, Any]:
    source_path = resolve_strategy_source(module, repo_root=repo_root)
    resolved_root = Path(repo_root).resolve()
    if source_path is None:
        return {
            "module": str(module or "").strip(),
            "path": "",
            "provenance_path": "",
            "exists": False,
            "sha256": "",
            "size_bytes": 0,
        }
    stat = source_path.stat()
    try:
        relative = source_path.relative_to(resolved_root)
        stable_path = relative.as_posix()
        if (
            len(relative.parts) == 3
            and relative.parts[:2] == ("research", "strategies")
            and source_path.suffix == ".py"
        ):
            stable_path = f"strategy_library/generated/{source_path.name}"
    except ValueError:
        # Keep external source locations as provenance only.  The module name
        # and source hash remain the stable identity for those sources.
        stable_path = f"<external>/{source_path.name}"
    return {
        "module": str(module or "").strip(),
        "path": stable_path,
        "provenance_path": str(source_path),
        "exists": True,
        "sha256": sha256_file(source_path),
        "size_bytes": int(stat.st_size),
    }


__all__ = ["resolve_strategy_source", "sha256_file", "stable_hash", "strategy_source_identity"]
