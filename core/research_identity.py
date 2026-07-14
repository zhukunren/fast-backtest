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


def resolve_strategy_source(module: str, *, repo_root: Path) -> Path | None:
    raw = str(module or "").strip()
    if not raw:
        return None
    path = Path(raw)
    if path.suffix.casefold() == ".py" or "/" in raw or "\\" in raw:
        resolved = path if path.is_absolute() else repo_root / path
        resolved = resolved.resolve()
        return resolved if resolved.is_file() else None
    candidate = (repo_root / Path(*raw.split("."))).with_suffix(".py").resolve()
    if candidate.is_file():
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
    if source_path is None:
        return {
            "module": str(module or "").strip(),
            "path": "",
            "exists": False,
            "sha256": "",
            "size_bytes": 0,
        }
    stat = source_path.stat()
    return {
        "module": str(module or "").strip(),
        "path": str(source_path),
        "exists": True,
        "sha256": sha256_file(source_path),
        "size_bytes": int(stat.st_size),
    }


def _panel_manifest_path(panel_path: Path) -> Path:
    if panel_path.suffix.casefold() == ".parquet":
        return panel_path.with_suffix(".manifest.json")
    return panel_path.with_name(f"{panel_path.name}.manifest.json")


def panel_data_identity(cfg: Any, *, verify_content: bool) -> dict[str, Any]:
    panel_cfg = getattr(cfg, "panel", None)
    source = str(getattr(panel_cfg, "source", "") or "").strip().casefold()
    raw_path = str(getattr(panel_cfg, "path", "") or "").strip()
    repo_root = Path(getattr(getattr(cfg, "paths", None), "repo_root", Path.cwd())).resolve()
    panel_path = Path(raw_path)
    if raw_path and not panel_path.is_absolute():
        panel_path = (repo_root / panel_path).resolve()
    elif raw_path:
        panel_path = panel_path.resolve()

    identity: dict[str, Any] = {
        "source": source,
        "path": str(panel_path) if raw_path else "",
        "exists": bool(raw_path and panel_path.exists()),
        "content_sha256": "",
        "content_verified": False,
        "manifest_path": "",
        "manifest_sha256": "",
        "declared_content_sha256": "",
        "declared_matches_content": None,
    }
    if source != "parquet" or not raw_path:
        identity["identity_hash"] = stable_hash(identity)
        return identity

    manifest_path = _panel_manifest_path(panel_path)
    identity["manifest_path"] = str(manifest_path)
    if manifest_path.is_file():
        identity["manifest_sha256"] = sha256_file(manifest_path)
        try:
            payload = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            payload = {}
        if isinstance(payload, dict):
            identity["declared_content_sha256"] = str(payload.get("file_sha256") or "").strip()

    if verify_content and panel_path.is_file():
        actual = sha256_file(panel_path)
        declared = str(identity.get("declared_content_sha256") or "")
        identity["content_sha256"] = actual
        identity["content_verified"] = True
        identity["declared_matches_content"] = None if not declared else declared == actual
    identity["identity_hash"] = stable_hash({key: value for key, value in identity.items() if key != "identity_hash"})
    return identity


__all__ = [
    "panel_data_identity",
    "resolve_strategy_source",
    "sha256_file",
    "stable_hash",
    "strategy_source_identity",
]
