"""Compatibility projection for preserving historical Web cache results."""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from backtest.artifacts import ArtifactGenerationError
from web.cache_generation import WebCacheSnapshot, resolve_current_web_cache
from web.cache_payload_contracts import meta_status


COMPATIBILITY_SCHEMA_VERSION = 1
PROJECTION_KEY = "cache_projection"
_ARTIFACT_FILES = (
    "daily_holdings.json",
    "market_state.json",
    "net_value.json",
    "position_changes.json",
    "positions.json",
    "trades.json",
)
_PRESERVED_META_KEYS = (
    "artifact_type",
    "schema_version",
    "strategy_module",
    "strategy_meta",
    "backtest",
    "execution_policy",
    "risk_control",
    "diagnostics",
    "audit",
    "robustness",
    "result",
    "library_strategy",
    "universe",
)
_SENSITIVE_KEYS = frozenset(
    {"token", "secret", "api_key", "password", "access_key", "secret_key"}
)
_OPERATIONAL_CONFIG_KEYS = frozenset({"clear_outputs"})
_STATIC_PROVENANCE_KEYS = frozenset(
    {"environment_fingerprint", "global_config_files"}
)


@dataclass(frozen=True, slots=True)
class WebCacheCompatibility:
    snapshot: WebCacheSnapshot
    previous_meta: dict[str, Any]


def _normalize_identity_config(
    value: Any,
    *,
    key: str = "",
    drop_keys: frozenset[str] = frozenset(),
) -> Any:
    if str(key).casefold() in _SENSITIVE_KEYS:
        return "<redacted>"
    if isinstance(value, Mapping):
        return {
            str(raw_key): _normalize_identity_config(
                raw_value,
                key=str(raw_key),
                drop_keys=drop_keys,
            )
            for raw_key, raw_value in sorted(
                value.items(), key=lambda item: str(item[0]).casefold()
            )
            if str(raw_key).casefold() not in drop_keys
        }
    if isinstance(value, (list, tuple)):
        return [_normalize_identity_config(item, drop_keys=drop_keys) for item in value]
    return value


def _cache_identity(meta: Mapping[str, Any]) -> dict[str, Any] | None:
    cache_config = meta.get("cache_config")
    evaluation = meta.get("evaluation_identity")
    if not isinstance(cache_config, Mapping) or not isinstance(evaluation, Mapping):
        return None
    required_cache = ("static", "source", "configured_window", "effective_window", "date_source")
    required_evaluation = ("effective_window", "data_cutoff", "data_manifest_hash", "resolved_config_hash")
    if any(key not in cache_config for key in required_cache):
        return None
    if any(key not in evaluation for key in required_evaluation):
        return None
    return {
        "strategy_module": str(meta.get("strategy_module") or ""),
        "status": meta_status(meta),
        "static": _normalize_identity_config(
            cache_config.get("static"), drop_keys=_STATIC_PROVENANCE_KEYS
        ),
        "source": copy.deepcopy(cache_config.get("source")),
        "configured_window": copy.deepcopy(cache_config.get("configured_window")),
        "effective_window": copy.deepcopy(cache_config.get("effective_window")),
        "date_source": str(cache_config.get("date_source") or ""),
        "data_cutoff": copy.deepcopy(
            cache_config.get("data_cutoff") or evaluation.get("data_cutoff")
        ),
        "data_manifest_hash": str(evaluation.get("data_manifest_hash") or ""),
        "resolved_config": _normalize_identity_config(
            evaluation.get("resolved_config") or {},
            drop_keys=_OPERATIONAL_CONFIG_KEYS,
        ),
    }


def is_compatible_previous_meta(
    previous_meta: Mapping[str, Any], current_meta: Mapping[str, Any]
) -> bool:
    previous = _cache_identity(previous_meta)
    current = _cache_identity(current_meta)
    return previous is not None and previous == current


def _same_non_source_identity(
    previous_meta: Mapping[str, Any], current_meta: Mapping[str, Any]
) -> bool:
    previous = _cache_identity(previous_meta)
    current = _cache_identity(current_meta)
    if previous is None or current is None:
        return False
    previous.pop("source", None)
    current.pop("source", None)
    return previous == current


def resolve_compatible_previous_cache(
    strategy_dir: Path, current_meta: Mapping[str, Any]
) -> WebCacheCompatibility | None:
    try:
        snapshot = resolve_current_web_cache(strategy_dir, force_validate=True)
        previous_meta = json.loads(
            snapshot.artifact_path("meta.json").read_text(encoding="utf-8")
        )
        if not isinstance(previous_meta, dict):
            return None
        if is_compatible_previous_meta(previous_meta, current_meta):
            return WebCacheCompatibility(snapshot=snapshot, previous_meta=previous_meta)
        projection = previous_meta.get(PROJECTION_KEY)
        current_cache = current_meta.get("cache_config")
        current_source = current_cache.get("source") if isinstance(current_cache, Mapping) else None
        migration_source = (
            str(projection.get("strategy_source_sha256") or "")
            if isinstance(projection, Mapping)
            else ""
        )
        current_source_sha256 = (
            str(current_source.get("sha256") or "")
            if isinstance(current_source, Mapping)
            else ""
        )
        if (
            not isinstance(projection, Mapping)
            or not migration_source
            or migration_source != current_source_sha256
            or not _same_non_source_identity(previous_meta, current_meta)
        ):
            return None
        return WebCacheCompatibility(snapshot=snapshot, previous_meta=previous_meta)
    except (ArtifactGenerationError, OSError, TypeError, ValueError, KeyError):
        return None


def projection_metadata(
    *, previous_generation_id: str, strategy_source_sha256: str = ""
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "schema_version": COMPATIBILITY_SCHEMA_VERSION,
        "kind": "historical_terminal_result_compatibility",
        "execution_semantics": "mark_to_market",
        "display_semantics": "historical_terminal_liquidation",
        "source": "previous_current_generation",
        "previous_generation_id": str(previous_generation_id),
        "execution_ledger": "projection_only",
    }
    if strategy_source_sha256:
        payload["strategy_source_sha256"] = str(strategy_source_sha256)
    return payload


def build_projected_meta(
    current_meta: Mapping[str, Any],
    previous_meta: Mapping[str, Any],
    *,
    previous_generation_id: str,
    strategy_source_sha256: str = "",
) -> dict[str, Any]:
    projected = copy.deepcopy(dict(current_meta))
    for key in _PRESERVED_META_KEYS:
        if key in previous_meta:
            projected[key] = copy.deepcopy(previous_meta[key])
    if "sparkline" in previous_meta:
        projected["sparkline"] = copy.deepcopy(previous_meta["sparkline"])
    previous_projection = previous_meta.get(PROJECTION_KEY)
    if not strategy_source_sha256 and isinstance(previous_projection, Mapping):
        strategy_source_sha256 = str(previous_projection.get("strategy_source_sha256") or "")
    projected[PROJECTION_KEY] = projection_metadata(
        previous_generation_id=previous_generation_id,
        strategy_source_sha256=strategy_source_sha256,
    )
    return projected


def copy_projected_artifacts(
    compatibility: WebCacheCompatibility, target_dir: Path
) -> tuple[str, ...]:
    previous_projection = compatibility.previous_meta.get(PROJECTION_KEY)
    source_sha256 = (
        str(previous_projection.get("strategy_source_sha256") or "")
        if isinstance(previous_projection, Mapping)
        else ""
    )
    marker = projection_metadata(
        previous_generation_id=compatibility.snapshot.generation_id,
        strategy_source_sha256=source_sha256,
    )
    copied: list[str] = []
    target_dir.mkdir(parents=True, exist_ok=True)
    for filename in _ARTIFACT_FILES:
        try:
            source = compatibility.snapshot.artifact_path(filename)
            if not source.is_file():
                continue
            payload = json.loads(source.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                continue
            payload = copy.deepcopy(payload)
            payload[PROJECTION_KEY] = copy.deepcopy(marker)
            (target_dir / filename).write_text(
                json.dumps(payload, ensure_ascii=False), encoding="utf-8"
            )
            copied.append(filename)
        except (ArtifactGenerationError, OSError, TypeError, ValueError, KeyError):
            continue
    return tuple(copied)


__all__ = [
    "COMPATIBILITY_SCHEMA_VERSION",
    "PROJECTION_KEY",
    "WebCacheCompatibility",
    "build_projected_meta",
    "copy_projected_artifacts",
    "is_compatible_previous_meta",
    "projection_metadata",
    "resolve_compatible_previous_cache",
]
