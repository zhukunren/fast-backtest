"""Immutable evidence helpers for agent-created strategy runs."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Mapping

from core.research_identity import sha256_file, stable_hash


SENSITIVE_KEY_PARTS = ("password", "passwd", "pwd", "secret", "token", "api_key", "apikey")


def _json_payload(value: Mapping[str, Any]) -> dict[str, Any]:
    return json.loads(json.dumps(dict(value), ensure_ascii=True, sort_keys=True, default=str))


def _sensitive_manifest_key(value: Any, *, prefix: str = "") -> str:
    if isinstance(value, Mapping):
        for raw_key, item in value.items():
            key = str(raw_key)
            path = f"{prefix}.{key}" if prefix else key
            if any(part in key.casefold() for part in SENSITIVE_KEY_PARTS):
                return path
            nested = _sensitive_manifest_key(item, prefix=path)
            if nested:
                return nested
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            nested = _sensitive_manifest_key(item, prefix=f"{prefix}[{index}]")
            if nested:
                return nested
    return ""


def load_agent_run_manifest(path: str | Path) -> dict[str, Any]:
    source = Path(path).resolve()
    payload = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("agent run manifest must contain a JSON object")
    return payload


def archive_agent_run_manifest(manifest: Mapping[str, Any], *, output_dir: Path) -> dict[str, Any]:
    payload = _json_payload(manifest)
    sensitive_key = _sensitive_manifest_key(payload)
    if sensitive_key:
        raise ValueError(f"agent run manifest contains a sensitive key: {sensitive_key}")
    path = output_dir / "agent_run_manifest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(str(tmp), str(path))
    return {
        "path": str(path),
        "sha256": stable_hash(payload),
        "schema_version": payload.get("schema_version"),
        "agent": str(payload.get("agent") or ""),
        "model": str(payload.get("model") or ""),
        "session_id": str(payload.get("session_id") or ""),
    }


def archive_candidate_source(source_path: Path, *, output_dir: Path) -> dict[str, Any]:
    source = source_path.resolve()
    archive = output_dir / "candidate_source.py"
    archive.parent.mkdir(parents=True, exist_ok=True)
    tmp = archive.with_suffix(archive.suffix + ".tmp")
    tmp.write_bytes(source.read_bytes())
    os.replace(str(tmp), str(archive))
    source_sha256 = sha256_file(source)
    archived_sha256 = sha256_file(archive)
    if source_sha256 != archived_sha256:
        raise ValueError("archived candidate source hash mismatch")
    return {
        "source_path": str(source),
        "archive_path": str(archive),
        "sha256": source_sha256,
        "size_bytes": int(archive.stat().st_size),
    }


__all__ = [
    "archive_agent_run_manifest",
    "archive_candidate_source",
    "load_agent_run_manifest",
]
