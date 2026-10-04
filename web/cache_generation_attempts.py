"""Latest-attempt pointer publication for Web cache generations."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Callable, Mapping


def attempt_error(meta: Mapping[str, Any]) -> str:
    for key in ("error", "reason", "message"):
        value = str(meta.get(key) or "").strip()
        if value:
            return value
    extra = meta.get("extra")
    if isinstance(extra, Mapping):
        for key in ("error", "reason", "message"):
            value = str(extra.get(key) or "").strip()
            if value:
                return value
    return ""


def record_latest_attempt(
    strategy_dir,
    *,
    generation_id: str,
    meta: Mapping[str, Any],
    activated: bool,
    current_identity: Callable[[object], tuple[Any, ...]],
    pointer_path: Callable[[object], object],
    write_json: Callable[[object, Mapping[str, Any]], None],
    artifact_error: type[Exception],
    schema_version: int,
    release_id: str,
    meta_status: Callable[[Mapping[str, Any]], str],
) -> None:
    evaluation = meta.get("evaluation_identity")
    evaluation = evaluation if isinstance(evaluation, Mapping) else {}
    try:
        current_generation_id = current_identity(strategy_dir)[3]
    except artifact_error:
        current_generation_id = ""
    write_json(
        pointer_path(strategy_dir),
        {
            "artifact_type": "web_cache_latest_attempt",
            "schema_version": schema_version,
            "release_id": release_id,
            "generation_id": generation_id,
            "status": meta_status(meta),
            "error": attempt_error(meta),
            "activated": bool(activated),
            "current_generation_id": current_generation_id,
            "evaluation_id": str(meta.get("evaluation_id") or evaluation.get("id") or ""),
            "evaluation_context_id": str(meta.get("evaluation_context_id") or evaluation.get("context_id") or ""),
            "run_kind": str(evaluation.get("run_kind") or ""),
            "recorded_at": datetime.now().isoformat(timespec="seconds"),
        },
    )


__all__ = ["attempt_error", "record_latest_attempt"]
