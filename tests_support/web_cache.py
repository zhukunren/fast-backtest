"""Helpers for building schema-v2 Web cache fixtures in tests."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from core.artifact_schema import ARTIFACT_SCHEMA_VERSION, artifact_schema_fields
from web.cache_generation import WEB_CACHE_ARTIFACT_SPECS, publish_web_cache_generation


def _normalized_payload(filename: str, payload: Any, generation_id: str) -> dict[str, Any]:
    spec = WEB_CACHE_ARTIFACT_SPECS[filename]
    if filename == "positions.json" and isinstance(payload, list):
        payload = {"records": payload}
    if filename == "position_changes.json" and isinstance(payload, list):
        payload = {"records": payload}
    if not isinstance(payload, dict):
        raise TypeError(f"fixture payload must be an object: {filename}")
    normalized = {
        **payload,
        **artifact_schema_fields(spec.artifact_type, ARTIFACT_SCHEMA_VERSION),
    }
    if filename == "meta.json":
        normalized.setdefault("run_id", generation_id)
        extra = normalized.get("extra")
        if not isinstance(extra, dict):
            extra = {}
            normalized["extra"] = extra
        extra.setdefault("status", "completed")
    return normalized


def publish_web_cache_fixture(
    strategy_dir: Path,
    *,
    flat_cache_dir: Path | None = None,
    generation_id: str = "fixture-run",
) -> Path:
    """Publish legacy-shaped fixture JSON through the production generation writer."""
    strategy_dir = Path(strategy_dir)
    source_dir = Path(flat_cache_dir) if flat_cache_dir is not None else strategy_dir / "cache"
    with tempfile.TemporaryDirectory(prefix=".web-cache-fixture-", dir=str(strategy_dir)) as temp_dir:
        materialized = Path(temp_dir)
        for filename in sorted(WEB_CACHE_ARTIFACT_SPECS, key=str.casefold):
            source_path = source_dir / filename
            if not source_path.is_file():
                continue
            payload = json.loads(source_path.read_text(encoding="utf-8"))
            normalized = _normalized_payload(filename, payload, generation_id)
            (materialized / filename).write_text(
                json.dumps(normalized, ensure_ascii=False),
                encoding="utf-8",
            )
        if not (materialized / "meta.json").is_file():
            meta = _normalized_payload("meta.json", {}, generation_id)
            (materialized / "meta.json").write_text(
                json.dumps(meta, ensure_ascii=False),
                encoding="utf-8",
            )
        if not (materialized / "net_value.json").is_file():
            meta_path = materialized / "meta.json"
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            extra = meta.get("extra") if isinstance(meta, dict) else None
            if isinstance(extra, dict) and extra.get("status") == "completed":
                extra["status"] = "no_signal"
                meta_path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        snapshot = publish_web_cache_generation(strategy_dir, generation_id, materialized)
    return snapshot.cache_dir


__all__ = ["publish_web_cache_fixture"]
