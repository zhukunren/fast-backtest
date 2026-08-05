"""Immutable schema-v2 generations for strategy-library Web caches."""
from __future__ import annotations

import json
import math
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping

from backtest.artifacts import (
    ArtifactGenerationError,
    ArtifactSource,
    GenerationSnapshot,
    RELEASE_ID,
    activate_generation,
    current_pointer_path,
    list_ready_generations,
    publish_artifact_generation,
    resolve_current_generation,
    resolve_generation,
    stage_artifact_generation,
)
from core.artifact_schema import ARTIFACT_SCHEMA_VERSION


WEB_CACHE_LAYOUT_VERSION = 1
WEB_CACHE_RELEASE_ID = (
    f"v{WEB_CACHE_LAYOUT_VERSION}-schema-v{ARTIFACT_SCHEMA_VERSION}"
)
WEB_CACHE_OUTPUT_DIR = "web_cache"
WEB_CACHE_ARTIFACT_DIR = "cache"


@dataclass(frozen=True, slots=True)
class WebCacheArtifactSpec:
    filename: str
    catalog_key: str
    artifact_type: str
    required: bool = False


_SPECS: tuple[WebCacheArtifactSpec, ...] = (
    WebCacheArtifactSpec("meta.json", "web_cache_meta", "run_metadata", required=True),
    WebCacheArtifactSpec("net_value.json", "web_cache_net_value", "net_value"),
    WebCacheArtifactSpec("trades.json", "web_cache_trades", "trades"),
    WebCacheArtifactSpec(
        "daily_holdings.json",
        "web_cache_daily_holdings",
        "daily_holdings",
    ),
    WebCacheArtifactSpec("market_state.json", "web_cache_market_state", "market_state"),
    WebCacheArtifactSpec("positions.json", "web_cache_positions", "positions"),
    WebCacheArtifactSpec(
        "position_changes.json",
        "web_cache_position_changes",
        "position_changes",
    ),
)
WEB_CACHE_ARTIFACT_SPECS: Mapping[str, WebCacheArtifactSpec] = MappingProxyType(
    {spec.filename: spec for spec in _SPECS}
)


@dataclass(frozen=True, slots=True)
class WebCacheSnapshot:
    strategy_dir: Path
    generation: GenerationSnapshot

    @property
    def generation_id(self) -> str:
        return self.generation.generation_id

    @property
    def cache_dir(self) -> Path:
        return self.generation.generation_dir / WEB_CACHE_ARTIFACT_DIR

    @property
    def manifest(self) -> dict[str, Any]:
        return self.generation.manifest

    def artifact_path(self, filename: str) -> Path:
        spec = _artifact_spec(filename)
        return self.generation.artifact_path(_relative_path(spec.filename))


def web_cache_output_root(strategy_dir: Path) -> Path:
    return Path(strategy_dir) / WEB_CACHE_OUTPUT_DIR


def web_cache_current_pointer_path(strategy_dir: Path) -> Path:
    return current_pointer_path(web_cache_output_root(strategy_dir))


def _relative_path(filename: str) -> str:
    return f"{WEB_CACHE_ARTIFACT_DIR}/{filename}"


def _artifact_spec(filename: str) -> WebCacheArtifactSpec:
    try:
        return WEB_CACHE_ARTIFACT_SPECS[str(filename)]
    except KeyError as exc:
        raise ArtifactGenerationError(f"unsupported Web cache artifact: {filename!r}") from exc


def _read_payload(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ArtifactGenerationError(f"cannot read Web cache artifact JSON: {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise ArtifactGenerationError(f"Web cache artifact root must be an object: {path}")
    return payload


def _validate_payload(path: Path, spec: WebCacheArtifactSpec) -> dict[str, Any]:
    payload = _read_payload(path)
    if payload.get("artifact_type") != spec.artifact_type:
        raise ArtifactGenerationError(
            f"Web cache artifact_type mismatch for {spec.filename}: "
            f"{payload.get('artifact_type')!r}"
        )
    if payload.get("schema_version") != ARTIFACT_SCHEMA_VERSION:
        raise ArtifactGenerationError(
            f"Web cache schema version mismatch for {spec.filename}: "
            f"{payload.get('schema_version')!r}"
        )
    _validate_payload_contract(payload, spec)
    return payload


def _meta_status(payload: Mapping[str, Any]) -> str:
    extra = payload.get("extra")
    extra_status = extra.get("status") if isinstance(extra, Mapping) else None
    return str(extra_status or payload.get("status") or "").strip()


def _require_list(payload: Mapping[str, Any], key: str, *, filename: str) -> list[Any]:
    value = payload.get(key)
    if not isinstance(value, list):
        raise ArtifactGenerationError(f"Web cache {filename} requires list field: {key}")
    return value


def _require_object(
    payload: Mapping[str, Any],
    key: str,
    *,
    filename: str,
) -> Mapping[str, Any]:
    value = payload.get(key)
    if not isinstance(value, Mapping):
        raise ArtifactGenerationError(f"Web cache {filename} requires object field: {key}")
    return value


def _normalize_cache_date(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%Y%m%d"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).strftime("%Y-%m-%d")
    except ValueError:
        return None


def _validate_numeric_series(
    values: list[Any],
    *,
    filename: str,
    key: str,
    expected_length: int,
    strictly_positive: bool = False,
) -> None:
    if len(values) != expected_length:
        raise ArtifactGenerationError(
            f"Web cache {filename} field length mismatch: {key}"
        )
    for value in values:
        try:
            number = float(value)
        except (TypeError, ValueError) as exc:
            raise ArtifactGenerationError(
                f"Web cache {filename} field contains a non-numeric value: "
                f"{key}={value!r}"
            ) from exc
        if not math.isfinite(number):
            raise ArtifactGenerationError(
                f"Web cache {filename} field contains a non-finite value: "
                f"{key}={value!r}"
            )
        if strictly_positive and number <= 0:
            raise ArtifactGenerationError(
                f"Web cache {filename} field must be positive: "
                f"{key}={value!r}"
            )


def _validate_payload_contract(
    payload: Mapping[str, Any],
    spec: WebCacheArtifactSpec,
) -> None:
    filename = spec.filename
    if filename == "meta.json":
        status = _meta_status(payload)
        if status not in {"completed", "no_signal", "failed", "config_failed"}:
            raise ArtifactGenerationError(f"Web cache meta has invalid status: {status!r}")
        return

    if filename == "net_value.json":
        dates = _require_list(payload, "dates", filename=filename)
        values = _require_list(payload, "net_value", filename=filename)
        if not dates or len(dates) != len(values):
            raise ArtifactGenerationError(
                "Web cache net_value dates and values must be non-empty and aligned"
            )
        if any(_normalize_cache_date(value) is None for value in dates):
            raise ArtifactGenerationError(
                "Web cache net_value contains an invalid date"
            )
        _validate_numeric_series(
            values,
            filename=filename,
            key="net_value",
            expected_length=len(dates),
            strictly_positive=True,
        )
        for key in (
            "drawdown",
            "utilization",
            "benchmark_net_value",
            "excess_net_value",
        ):
            if key in payload:
                series = _require_list(payload, key, filename=filename)
                _validate_numeric_series(
                    series,
                    filename=filename,
                    key=key,
                    expected_length=len(dates),
                )
        portfolios = payload.get("portfolios")
        if portfolios is not None:
            if not isinstance(portfolios, Mapping):
                raise ArtifactGenerationError(
                    "Web cache net_value portfolios must be an object"
                )
            for key, raw_series in portfolios.items():
                if not isinstance(raw_series, list):
                    raise ArtifactGenerationError(
                        f"Web cache net_value portfolio must be a list: {key}"
                    )
                _validate_numeric_series(
                    raw_series,
                    filename=filename,
                    key=f"portfolios.{key}",
                    expected_length=len(dates),
                    strictly_positive=True,
                )
        return

    if filename == "daily_holdings.json":
        _require_list(payload, "dates", filename=filename)
        for key in ("holdings_by_date", "summary_by_date"):
            _require_object(payload, key, filename=filename)
        return

    if filename in {"positions.json", "position_changes.json"}:
        _require_list(payload, "records", filename=filename)
        return

    if filename == "trades.json":
        body_fields = {
            "records": list,
            "execution_records": list,
            "order_records": list,
            "diagnostics": Mapping,
            "execution_meta": Mapping,
            "order_meta": Mapping,
            "fills_ledger": Mapping,
        }
        if not any(key in payload for key in body_fields):
            raise ArtifactGenerationError(
                "Web cache trades requires at least one supported data field"
            )
        for key in ("records", "execution_records", "order_records"):
            if key in payload and not isinstance(payload.get(key), list):
                raise ArtifactGenerationError(
                    f"Web cache {filename} field must be a list: {key}"
                )
        for key in ("diagnostics", "execution_meta", "order_meta", "fills_ledger"):
            if key in payload and not isinstance(payload.get(key), Mapping):
                raise ArtifactGenerationError(
                    f"Web cache {filename} field must be an object: {key}"
                )
        return

    if filename == "market_state.json":
        _require_object(payload, "states", filename=filename)
        _require_list(payload, "observations", filename=filename)


def _manifest_entries(snapshot: GenerationSnapshot) -> dict[str, dict[str, Any]]:
    entries: dict[str, dict[str, Any]] = {}
    for raw in snapshot.manifest.get("artifacts", []):
        if not isinstance(raw, dict):
            raise ArtifactGenerationError("Web cache manifest contains a non-object artifact entry")
        relative_path = str(raw.get("relative_path") or "")
        if relative_path in entries:
            raise ArtifactGenerationError(f"Web cache manifest contains duplicate path: {relative_path}")
        entries[relative_path] = raw
    return entries


def _validate_snapshot(strategy_dir: Path, generation: GenerationSnapshot) -> WebCacheSnapshot:
    if generation.release_id != WEB_CACHE_RELEASE_ID or RELEASE_ID != WEB_CACHE_RELEASE_ID:
        raise ArtifactGenerationError(
            "Web cache release identity does not match its layout/schema contract"
        )
    entries = _manifest_entries(generation)
    allowed_paths = {_relative_path(spec.filename): spec for spec in _SPECS}
    unknown = sorted(set(entries) - set(allowed_paths), key=str.casefold)
    if unknown:
        raise ArtifactGenerationError(f"Web cache manifest contains unsupported paths: {unknown}")

    for spec in _SPECS:
        relative_path = _relative_path(spec.filename)
        entry = entries.get(relative_path)
        if entry is None:
            if spec.required:
                raise ArtifactGenerationError(f"required Web cache artifact is missing: {spec.filename}")
            continue
        if entry.get("catalog_key") != spec.catalog_key:
            raise ArtifactGenerationError(f"Web cache catalog key mismatch: {spec.filename}")
        if bool(entry.get("required")) != spec.required:
            raise ArtifactGenerationError(f"Web cache required flag mismatch: {spec.filename}")
        _validate_payload(generation.artifact_path(relative_path), spec)

    meta = _validate_payload(
        generation.artifact_path(_relative_path("meta.json")),
        _artifact_spec("meta.json"),
    )
    status = _meta_status(meta)
    if status == "completed" and _relative_path("net_value.json") not in entries:
        raise ArtifactGenerationError("completed Web cache generation is missing net_value.json")
    return WebCacheSnapshot(strategy_dir=Path(strategy_dir), generation=generation)


def publish_web_cache_generation(
    strategy_dir: Path,
    generation_id: str,
    source_dir: Path,
) -> WebCacheSnapshot:
    """Validate and atomically publish one materialized Web cache directory."""
    source_root = Path(source_dir)
    sources: list[ArtifactSource] = []
    payloads: dict[str, dict[str, Any]] = {}
    for spec in _SPECS:
        path = source_root / spec.filename
        if not path.is_file():
            if spec.required:
                raise ArtifactGenerationError(f"required Web cache source is missing: {path}")
            continue
        payloads[spec.filename] = _validate_payload(path, spec)
        sources.append(
            ArtifactSource(
                path=path,
                relative_path=_relative_path(spec.filename),
                catalog_key=spec.catalog_key,
                required=spec.required,
            )
        )

    meta = payloads["meta.json"]
    status = _meta_status(meta)
    if status == "completed" and "net_value.json" not in payloads:
        raise ArtifactGenerationError("completed Web cache generation is missing net_value.json")

    output_root = web_cache_output_root(strategy_dir)
    stage_artifact_generation(output_root, generation_id, sources)
    generation = publish_artifact_generation(output_root, generation_id)
    return _validate_snapshot(Path(strategy_dir), generation)


def resolve_current_web_cache(strategy_dir: Path) -> WebCacheSnapshot:
    generation = resolve_current_generation(web_cache_output_root(strategy_dir))
    return _validate_snapshot(Path(strategy_dir), generation)


def resolve_web_cache_generation(strategy_dir: Path, generation_id: str) -> WebCacheSnapshot:
    generation = resolve_generation(web_cache_output_root(strategy_dir), generation_id)
    return _validate_snapshot(Path(strategy_dir), generation)


def activate_web_cache_generation(strategy_dir: Path, generation_id: str) -> WebCacheSnapshot:
    output_root = web_cache_output_root(strategy_dir)
    generation = resolve_generation(output_root, generation_id)
    snapshot = _validate_snapshot(Path(strategy_dir), generation)
    activate_generation(output_root, generation_id)
    return snapshot


def list_web_cache_generations(strategy_dir: Path) -> tuple[str, ...]:
    return list_ready_generations(web_cache_output_root(strategy_dir))


def inspect_current_web_cache(strategy_dir: Path) -> dict[str, Any]:
    pointer = web_cache_current_pointer_path(strategy_dir)
    try:
        snapshot = resolve_current_web_cache(strategy_dir)
    except ArtifactGenerationError as exc:
        return {
            "ok": False,
            "has_pointer": pointer.is_file(),
            "generation_id": "",
            "cache_dir": "",
            "artifact_count": 0,
            "size_bytes": 0,
            "error": str(exc),
        }
    summary = snapshot.manifest.get("summary")
    summary = summary if isinstance(summary, dict) else {}
    return {
        "ok": True,
        "has_pointer": True,
        "generation_id": snapshot.generation_id,
        "cache_dir": str(snapshot.cache_dir),
        "artifact_count": int(summary.get("artifact_count") or 0),
        "size_bytes": int(summary.get("size_bytes") or 0),
        "error": "",
    }


def clear_web_cache_generations(strategy_dir: Path) -> bool:
    root = web_cache_output_root(strategy_dir)
    if not root.is_dir():
        return False
    shutil.rmtree(root)
    return True


__all__ = [
    "WEB_CACHE_ARTIFACT_SPECS",
    "WEB_CACHE_LAYOUT_VERSION",
    "WEB_CACHE_RELEASE_ID",
    "WebCacheArtifactSpec",
    "WebCacheSnapshot",
    "activate_web_cache_generation",
    "clear_web_cache_generations",
    "inspect_current_web_cache",
    "list_web_cache_generations",
    "publish_web_cache_generation",
    "resolve_current_web_cache",
    "resolve_web_cache_generation",
    "web_cache_current_pointer_path",
    "web_cache_output_root",
]
