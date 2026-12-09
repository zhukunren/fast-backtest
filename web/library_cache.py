"""Current-generation cache access and diagnostics for the Web library."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from backtest.artifacts import ArtifactGenerationError
from web.cache_generation import WebCacheSnapshot, WebCacheState, read_web_cache_state, resolve_current_web_cache
from web.cache_payload_contracts import meta_error, meta_status
from web.library_cache_identity import _cached_meta_window
from web.library_metadata import LIBRARY_ROOT, _strategy_config_parse_error


@dataclass(frozen=True, slots=True)
class LibraryCacheContext:
    state: WebCacheState
    meta: dict[str, Any] | None

    @property
    def snapshot(self) -> WebCacheSnapshot | None:
        return self.state.snapshot


def _resolve_library_cache_context(name: str, *, snapshot: WebCacheSnapshot | None = None) -> LibraryCacheContext:
    """Read the cache inputs needed for one catalog or detail projection."""
    state = (
        read_web_cache_state(LIBRARY_ROOT / name)
        if snapshot is None
        else WebCacheState(snapshot=snapshot, has_pointer=False, current_error="", latest_attempt={})
    )
    meta = _read_cached_meta_raw(name, snapshot=state.snapshot) if state.snapshot is not None else None
    return LibraryCacheContext(state, meta)


def _resolve_library_cache_snapshot(name: str) -> WebCacheSnapshot | None:
    try:
        return resolve_current_web_cache(LIBRARY_ROOT / name)
    except ArtifactGenerationError:
        return None


def _snapshot_artifact_path(snapshot: WebCacheSnapshot, filename: str) -> Path | None:
    try:
        return snapshot.artifact_path(filename)
    except (ArtifactGenerationError, KeyError):
        return None


def _read_snapshot_artifact(snapshot: WebCacheSnapshot, filename: str) -> dict[str, Any] | None:
    path = _snapshot_artifact_path(snapshot, filename)
    if path is None or not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return payload if isinstance(payload, dict) else None


def _read_cached_meta_raw(name: str, *, snapshot: WebCacheSnapshot | None = None) -> dict[str, Any] | None:
    snapshot = snapshot or _resolve_library_cache_snapshot(name)
    if snapshot is None:
        return None
    return _read_snapshot_artifact(snapshot, "meta.json")


def _diagnose_library_cache(
    name: str, cache: LibraryCacheContext, *, config_error: str | None = None
) -> dict[str, Any]:
    directory = LIBRARY_ROOT / name
    cfg_path = directory / "config.ini"
    state = cache.state
    generation = state.generation_fields()
    base: dict[str, Any] = {
        "name": name,
        "cache_status": "missing",
        "cache_reason": "",
        "has_cache_dir": generation["ok"],
        "cache_generation_id": generation["generation_id"],
        "cache_artifact_count": generation["artifact_count"],
        "cache_size_bytes": generation["size_bytes"],
        "cache_actual_start_time": "",
        "cache_actual_end_time": "",
        "cache_date_source": "",
        "evaluation_id": "",
        "evaluation_context_id": "",
        "evaluation_run_kind": "",
        "latest_attempt_generation_id": "",
        "latest_attempt_status": "",
        "latest_attempt_error": "",
        "latest_attempt_activated": False,
    }
    if state.latest_attempt:
        base.update(state.attempt_fields())
    if state.snapshot is None:
        if state.has_pointer:
            base.update(
                {"cache_status": "invalid", "cache_reason": state.current_error or "Web cache generation 校验失败"}
            )
        else:
            base["cache_reason"] = "缺少 schema-v2 Web cache current generation"
        return base
    if not cfg_path.is_file():
        base.update({"cache_status": "invalid", "cache_reason": "缺少 config.ini"})
        return base

    if config_error is None:
        config_error = _strategy_config_parse_error(cfg_path)
    if config_error:
        base.update({"cache_status": "invalid", "cache_reason": f"config.ini 解析失败：{config_error}"})
        return base

    cached_meta = cache.meta
    window = _cached_meta_window(cached_meta)
    base["cache_actual_start_time"] = window["start_time"]
    base["cache_actual_end_time"] = window["end_time"]
    if isinstance(cached_meta, dict):
        evaluation = cached_meta.get("evaluation_identity")
        if isinstance(evaluation, dict):
            base["evaluation_id"] = str(evaluation.get("id") or cached_meta.get("evaluation_id") or "")
            base["evaluation_context_id"] = str(
                evaluation.get("context_id") or cached_meta.get("evaluation_context_id") or ""
            )
            base["evaluation_run_kind"] = str(evaluation.get("run_kind") or "")
        signature = cached_meta.get("cache_config")
        if isinstance(signature, dict):
            base["cache_date_source"] = str(signature.get("date_source") or "")
    if cached_meta is None:
        base.update({"cache_status": "invalid", "cache_reason": "缺少 meta.json"})
        return base

    status = meta_status(cached_meta)
    if status in {"failed", "config_failed", "error"}:
        base.update({"cache_status": "failed", "cache_reason": meta_error(cached_meta)})
        return base

    base["cache_status"] = "valid"
    return base


def diagnose_library_cache(name: str) -> dict[str, Any]:
    return _diagnose_library_cache(name, _resolve_library_cache_context(name))


def _cache_current_for_config(name: str, *, snapshot: WebCacheSnapshot | None = None) -> bool:
    directory = LIBRARY_ROOT / name
    snapshot = snapshot or _resolve_library_cache_snapshot(name)
    if snapshot is None:
        return False
    cfg_path = directory / "config.ini"
    if not cfg_path.is_file():
        return False
    # A current generation is a historical Web result.  Its usability is
    # determined by generation/artifact validation and run status, not by
    # whether today's strategy source or config still matches the run.
    cached_meta = _read_cached_meta_raw(name, snapshot=snapshot)
    if cached_meta is None:
        return False
    return meta_status(cached_meta) not in {"failed", "config_failed", "error"}
