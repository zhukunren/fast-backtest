"""Current-generation cache access and diagnostics for the Web library."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from backtest.artifacts import ArtifactGenerationError
from web.cache_generation import (
    WebCacheSnapshot,
    read_latest_web_cache_attempt_pointer,
    resolve_current_web_cache,
    resolve_current_web_cache_with_attempt,
    web_cache_current_pointer_path,
)
from web.library_cache_identity import _cached_meta_window
from web.library_metadata import LIBRARY_ROOT, _strategy_config_parse_error


@dataclass(frozen=True, slots=True)
class LibraryCacheContext:
    snapshot: WebCacheSnapshot | None
    generation_diag: dict[str, Any]
    meta: dict[str, Any] | None
    latest_attempt: dict[str, Any]


def _resolve_library_cache_context(name: str) -> LibraryCacheContext:
    """Read the cache inputs needed for one catalog or detail projection."""
    strategy_dir = LIBRARY_ROOT / name
    try:
        snapshot, latest_attempt = resolve_current_web_cache_with_attempt(strategy_dir)
    except ArtifactGenerationError as exc:
        return LibraryCacheContext(
            snapshot=None,
            generation_diag={
                "ok": False,
                "has_pointer": web_cache_current_pointer_path(strategy_dir).is_file(),
                "generation_id": "",
                "cache_dir": "",
                "artifact_count": 0,
                "size_bytes": 0,
                "error": str(exc),
            },
            meta=None,
            latest_attempt=_read_latest_attempt(name),
        )
    summary = snapshot.manifest.get("summary")
    summary = summary if isinstance(summary, dict) else {}
    return LibraryCacheContext(
        snapshot=snapshot,
        generation_diag={
            "ok": True,
            "has_pointer": True,
            "generation_id": snapshot.generation_id,
            "cache_dir": str(snapshot.cache_dir),
            "artifact_count": int(summary.get("artifact_count") or 0),
            "size_bytes": int(summary.get("size_bytes") or 0),
            "error": "",
        },
        meta=_read_cached_meta_raw(name, snapshot=snapshot),
        latest_attempt=latest_attempt,
    )


def _resolve_library_cache_snapshot(name: str) -> WebCacheSnapshot | None:
    try:
        return resolve_current_web_cache(LIBRARY_ROOT / name)
    except ArtifactGenerationError:
        return None


def _read_latest_attempt(name: str) -> dict[str, Any]:
    """Read the committed attempt without revalidating cache artifacts."""
    try:
        return read_latest_web_cache_attempt_pointer(LIBRARY_ROOT / name) or {}
    except ArtifactGenerationError:
        return {}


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


def _cached_status(cached_meta: dict[str, Any] | None) -> str:
    if not isinstance(cached_meta, dict):
        return ""
    extra = cached_meta.get("extra")
    if isinstance(extra, dict):
        status = str(extra.get("status") or "").strip()
        if status:
            return status
    return str(cached_meta.get("status") or "").strip()


def _cached_error(cached_meta: dict[str, Any] | None) -> str:
    if not isinstance(cached_meta, dict):
        return ""
    for key in ("error", "reason", "message"):
        text = str(cached_meta.get(key) or "").strip()
        if text:
            return text
    extra = cached_meta.get("extra")
    if isinstance(extra, dict):
        for key in ("error", "reason", "message"):
            text = str(extra.get(key) or "").strip()
            if text:
                return text
    return ""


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
    generation_diag = cache.generation_diag
    base: dict[str, Any] = {
        "name": name,
        "cache_status": "missing",
        "cache_reason": "",
        "has_cache_dir": bool(generation_diag.get("ok")),
        "cache_generation_id": str(generation_diag.get("generation_id") or ""),
        "cache_artifact_count": int(generation_diag.get("artifact_count") or 0),
        "cache_size_bytes": int(generation_diag.get("size_bytes") or 0),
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
    latest = cache.latest_attempt
    if latest:
        base.update(
            {
                "latest_attempt_generation_id": str(latest.get("generation_id") or ""),
                "latest_attempt_status": str(latest.get("status") or ""),
                "latest_attempt_error": str(latest.get("error") or ""),
                "latest_attempt_activated": bool(latest.get("activated")),
                "latest_attempt_evaluation_id": str(latest.get("evaluation_id") or ""),
                "latest_attempt_evaluation_context_id": str(latest.get("evaluation_context_id") or ""),
                "latest_attempt_run_kind": str(latest.get("run_kind") or ""),
            }
        )
    if not bool(generation_diag.get("ok")):
        if bool(generation_diag.get("has_pointer")):
            base.update(
                {
                    "cache_status": "invalid",
                    "cache_reason": str(generation_diag.get("error") or "Web cache generation 校验失败"),
                }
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

    status = _cached_status(cached_meta)
    if status in {"failed", "config_failed", "error"}:
        base.update({"cache_status": "failed", "cache_reason": _cached_error(cached_meta)})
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
    return _cached_status(cached_meta) not in {"failed", "config_failed", "error"}
