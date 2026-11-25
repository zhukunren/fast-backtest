"""Immutable schema-v2 generations for strategy-library Web caches."""

from __future__ import annotations

import json
import logging
import os
import shutil
import tempfile
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping
from uuid import uuid4

from backtest.artifacts import (
    ArtifactGenerationError,
    ArtifactSource,
    GenerationSnapshot,
    activate_generation,
    current_pointer_path,
    list_ready_generations,
    publish_artifact_generation,
    resolve_current_generation,
    resolve_generation,
    stage_artifact_generation,
)
from backtest.artifacts.protocols import GENERATION_PROTOCOL_VERSION, RELEASE_ID
from core.artifact_schema import ARTIFACT_SCHEMA_VERSION
from core.output_lock import output_run_lock
from web.cache_payload_contracts import manifest_entries as _manifest_entries
from web.cache_payload_contracts import meta_status as _meta_status
from web.cache_payload_contracts import read_payload as _read_payload
from web.cache_payload_contracts import validate_payload as _validate_payload

WEB_CACHE_LAYOUT_VERSION = 1
WEB_CACHE_RELEASE_ID = f"v{WEB_CACHE_LAYOUT_VERSION}-schema-v{ARTIFACT_SCHEMA_VERSION}"
WEB_CACHE_OUTPUT_DIR = "web_cache"
WEB_CACHE_ARTIFACT_DIR = "cache"
WEB_CACHE_LATEST_ATTEMPT_FILE = "latest_attempt.json"
WEB_CACHE_ATTEMPT_SCHEMA_VERSION = 1
WebCachePointerIdentity = tuple[str, int, str, str, str]
_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class WebCacheArtifactSpec:
    filename: str
    catalog_key: str
    artifact_type: str
    required: bool = False


_SPECS: tuple[WebCacheArtifactSpec, ...] = (
    WebCacheArtifactSpec("meta.json", "web_cache_meta", "run_metadata", required=True),
    WebCacheArtifactSpec("net_value.json", "web_cache_net_value", "net_value"),
    WebCacheArtifactSpec("benchmark.json", "web_cache_benchmark", "benchmark_curves"),
    WebCacheArtifactSpec("trades.json", "web_cache_trades", "trades"),
    WebCacheArtifactSpec("daily_holdings.json", "web_cache_daily_holdings", "daily_holdings"),
    WebCacheArtifactSpec("market_state.json", "web_cache_market_state", "market_state"),
    WebCacheArtifactSpec("positions.json", "web_cache_positions", "positions"),
    WebCacheArtifactSpec("position_changes.json", "web_cache_position_changes", "position_changes"),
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


@dataclass(frozen=True, slots=True)
class PreparedWebCacheGeneration:
    strategy_dir: Path
    generation: GenerationSnapshot
    pointer: dict[str, Any]
    meta: dict[str, Any]


@dataclass(frozen=True, slots=True)
class _ValidatedCurrentSnapshot:
    pointer_identity: WebCachePointerIdentity
    snapshot: WebCacheSnapshot


_VALIDATED_CURRENT_SNAPSHOTS: dict[Path, _ValidatedCurrentSnapshot] = {}
_VALIDATED_CURRENT_SNAPSHOTS_LOCK = threading.RLock()


def web_cache_output_root(strategy_dir: Path) -> Path:
    return Path(strategy_dir) / WEB_CACHE_OUTPUT_DIR


def web_cache_current_pointer_path(strategy_dir: Path) -> Path:
    return current_pointer_path(web_cache_output_root(strategy_dir))


def web_cache_latest_attempt_pointer_path(strategy_dir: Path) -> Path:
    return web_cache_output_root(strategy_dir) / WEB_CACHE_LATEST_ATTEMPT_FILE


def _strategy_cache_key(strategy_dir: Path) -> Path:
    return Path(strategy_dir).resolve(strict=False)


def _write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.{uuid4().hex}.tmp")
    try:
        temp_path.write_text(json.dumps(dict(payload), ensure_ascii=False, sort_keys=True), encoding="utf-8")
        temp_path.replace(path)
    except Exception:
        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _pointer_identity(pointer: Mapping[str, Any]) -> WebCachePointerIdentity:
    artifact_type = str(pointer.get("artifact_type") or "")
    protocol_version = pointer.get("protocol_version")
    release_id = str(pointer.get("release_id") or "")
    generation_id = str(pointer.get("generation_id") or "")
    manifest_sha256 = str(pointer.get("manifest_sha256") or "")
    if artifact_type != "artifact_generation_current":
        raise ArtifactGenerationError("current generation pointer has an invalid artifact_type")
    if protocol_version != GENERATION_PROTOCOL_VERSION:
        raise ArtifactGenerationError("current generation pointer protocol version is unsupported")
    if release_id != WEB_CACHE_RELEASE_ID:
        raise ArtifactGenerationError("current generation pointer release id is unsupported")
    if not generation_id or len(manifest_sha256) != 64:
        raise ArtifactGenerationError("current generation pointer has an invalid identity")
    return (artifact_type, int(protocol_version), release_id, generation_id, manifest_sha256)


def _read_current_pointer(strategy_dir: Path) -> dict[str, Any]:
    return _read_payload(web_cache_current_pointer_path(strategy_dir))


def _current_pointer_identity(strategy_dir: Path) -> WebCachePointerIdentity:
    return _pointer_identity(_read_current_pointer(strategy_dir))


def read_web_cache_pointer_identity(strategy_dir: Path) -> WebCachePointerIdentity | None:
    """Capture the current pointer for a later compare-and-invalidate."""
    try:
        return _current_pointer_identity(strategy_dir)
    except ArtifactGenerationError:
        return None


def invalidate_current_web_cache_if_expected(strategy_dir: Path, expected: WebCachePointerIdentity) -> bool:
    """Hide the expected current generation under the caller's strategy output lock."""
    if read_web_cache_pointer_identity(strategy_dir) != expected:
        return False
    web_cache_current_pointer_path(strategy_dir).unlink()
    invalidate_web_cache_snapshot_cache(strategy_dir)
    return True


def _cache_validated_current_snapshot(strategy_dir: Path, snapshot: WebCacheSnapshot) -> None:
    identity = _current_pointer_identity(strategy_dir)
    if identity[3] != snapshot.generation_id:
        raise ArtifactGenerationError("current generation changed during validation")
    with _VALIDATED_CURRENT_SNAPSHOTS_LOCK:
        _VALIDATED_CURRENT_SNAPSHOTS[_strategy_cache_key(strategy_dir)] = _ValidatedCurrentSnapshot(identity, snapshot)


def invalidate_web_cache_snapshot_cache(strategy_dir: Path | None = None) -> None:
    with _VALIDATED_CURRENT_SNAPSHOTS_LOCK:
        if strategy_dir is None:
            _VALIDATED_CURRENT_SNAPSHOTS.clear()
        else:
            _VALIDATED_CURRENT_SNAPSHOTS.pop(_strategy_cache_key(strategy_dir), None)


def _relative_path(filename: str) -> str:
    return f"{WEB_CACHE_ARTIFACT_DIR}/{filename}"


def _artifact_spec(filename: str) -> WebCacheArtifactSpec:
    try:
        return WEB_CACHE_ARTIFACT_SPECS[str(filename)]
    except KeyError as exc:
        raise ArtifactGenerationError(f"unsupported Web cache artifact: {filename!r}") from exc


def _validate_curve_artifacts(status: str, dates: Mapping[str, list[Any]]) -> None:
    net_value_dates = dates.get("net_value.json")
    if status == "completed" and net_value_dates is None:
        raise ArtifactGenerationError("completed Web cache generation is missing net_value.json")
    benchmark_dates = dates.get("benchmark.json")
    if benchmark_dates is not None and benchmark_dates != net_value_dates:
        raise ArtifactGenerationError("Web cache benchmark.json dates must match net_value.json")


def _validate_snapshot(strategy_dir: Path, generation: GenerationSnapshot) -> WebCacheSnapshot:
    if generation.release_id != WEB_CACHE_RELEASE_ID or RELEASE_ID != WEB_CACHE_RELEASE_ID:
        raise ArtifactGenerationError("Web cache release identity does not match its layout/schema contract")
    entries = _manifest_entries(generation)
    allowed_paths = {_relative_path(spec.filename): spec for spec in _SPECS}
    unknown = sorted(set(entries) - set(allowed_paths), key=str.casefold)
    if unknown:
        raise ArtifactGenerationError(f"Web cache manifest contains unsupported paths: {unknown}")

    status = ""
    curve_dates: dict[str, list[Any]] = {}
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
        payload = _validate_payload(generation.artifact_path(relative_path), spec)
        if spec.filename == "meta.json":
            status = _meta_status(payload)
        elif spec.filename in {"net_value.json", "benchmark.json"}:
            curve_dates[spec.filename] = payload["dates"]
        del payload

    _validate_curve_artifacts(status, curve_dates)
    return WebCacheSnapshot(strategy_dir=Path(strategy_dir), generation=generation)


def _publish_unactivated_generation(
    strategy_dir: Path, generation_id: str, sources: list[ArtifactSource]
) -> GenerationSnapshot:
    """Finalize a READY generation without ever changing the default pointer."""
    strategy_root = Path(strategy_dir)
    strategy_root.mkdir(parents=True, exist_ok=True)
    output_root = web_cache_output_root(strategy_root)
    with tempfile.TemporaryDirectory(prefix=".web-cache-history-", dir=str(strategy_root)) as temp_dir:
        temporary_output_root = Path(temp_dir) / WEB_CACHE_OUTPUT_DIR
        stage_artifact_generation(temporary_output_root, generation_id, sources)
        staged = publish_artifact_generation(temporary_output_root, generation_id)
        relative_generation_dir = staged.generation_dir.relative_to(temporary_output_root)
        destination = output_root / relative_generation_dir
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            raise ArtifactGenerationError(f"artifact generation is immutable and already exists: {destination}")
        os.replace(staged.generation_dir, destination)

    try:
        return resolve_generation(output_root, generation_id)
    except Exception:
        shutil.rmtree(destination, ignore_errors=True)
        raise


def _attempt_error(meta: Mapping[str, Any]) -> str:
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


def _latest_attempt_payload(
    *, generation_id: str, meta: Mapping[str, Any], activated: bool, current_generation_id: str, activation_id: str
) -> dict[str, Any]:
    evaluation = meta.get("evaluation_identity")
    evaluation = evaluation if isinstance(evaluation, Mapping) else {}
    return {
        "artifact_type": "web_cache_latest_attempt",
        "schema_version": WEB_CACHE_ATTEMPT_SCHEMA_VERSION,
        "release_id": WEB_CACHE_RELEASE_ID,
        "generation_id": generation_id,
        "status": _meta_status(meta),
        "error": _attempt_error(meta),
        "activated": activated,
        "current_generation_id": current_generation_id,
        "current_activation_id": activation_id,
        "evaluation_id": str(meta.get("evaluation_id") or evaluation.get("id") or ""),
        "evaluation_context_id": str(meta.get("evaluation_context_id") or evaluation.get("context_id") or ""),
        "run_kind": str(evaluation.get("run_kind") or ""),
        "recorded_at": datetime.now().isoformat(timespec="seconds"),
    }


def _record_latest_attempt(strategy_dir: Path, *, generation_id: str, meta: Mapping[str, Any], activated: bool) -> None:
    activation_id = ""
    try:
        current = _read_current_pointer(strategy_dir)
        current_generation_id = _pointer_identity(current)[3]
        activation_id = str(current.get("activation_id") or "")
    except ArtifactGenerationError:
        current_generation_id = ""
    _write_json_atomic(
        web_cache_latest_attempt_pointer_path(strategy_dir),
        _latest_attempt_payload(
            generation_id=generation_id,
            meta=meta,
            activated=activated,
            current_generation_id=current_generation_id,
            activation_id=activation_id,
        ),
    )


def publish_web_cache_generation(
    strategy_dir: Path, generation_id: str, source_dir: Path, *, activate: bool = True
) -> WebCacheSnapshot:
    """Publish one generation while excluding concurrent clear/replace calls."""
    with output_run_lock(Path(strategy_dir), run_id=str(generation_id), purpose="web_cache_publish"):
        return _publish_web_cache_generation(strategy_dir, generation_id, source_dir, activate=activate)


def _publish_web_cache_generation(
    strategy_dir: Path, generation_id: str, source_dir: Path, *, activate: bool = True
) -> WebCacheSnapshot:
    """Validate and publish a cache generation, optionally without activation."""
    if activate:
        with prepare_web_cache_generation(Path(strategy_dir), generation_id, source_dir) as prepared:
            return install_prepared_web_cache(prepared)
    sources, meta = _validated_cache_sources(source_dir)
    strategy_path = Path(strategy_dir)
    generation = _publish_unactivated_generation(strategy_path, generation_id, sources)
    snapshot = _validate_snapshot(strategy_path, generation)
    _record_latest_attempt(strategy_path, generation_id=generation_id, meta=meta, activated=False)
    return snapshot


def _validated_cache_sources(source_dir: Path) -> tuple[list[ArtifactSource], dict[str, Any]]:
    source_root = Path(source_dir)
    sources: list[ArtifactSource] = []
    curve_dates: dict[str, list[Any]] = {}
    meta: dict[str, Any] = {}
    for spec in _SPECS:
        path = source_root / spec.filename
        if not path.is_file():
            if spec.required:
                raise ArtifactGenerationError(f"required Web cache source is missing: {path}")
            continue
        payload = _validate_payload(path, spec)
        if spec.filename == "meta.json":
            meta = payload
        elif spec.filename in {"net_value.json", "benchmark.json"}:
            curve_dates[spec.filename] = payload["dates"]
        # Body payloads are needed only for this validation. Do not retain
        # decoded source copies across staging and final snapshot validation.
        del payload
        sources.append(
            ArtifactSource(
                path=path,
                relative_path=_relative_path(spec.filename),
                catalog_key=spec.catalog_key,
                required=spec.required,
            )
        )

    _validate_curve_artifacts(_meta_status(meta), curve_dates)
    return sources, meta


@contextmanager
def prepare_web_cache_generation(
    strategy_dir: Path, generation_id: str, source_dir: Path
) -> Iterator[PreparedWebCacheGeneration]:
    """Finalize and validate a generation in a private directory on the destination volume."""
    sources, meta = _validated_cache_sources(source_dir)
    strategy_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".web-cache-ready-", dir=strategy_dir) as temporary:
        output_root = Path(temporary)
        stage_artifact_generation(output_root, generation_id, sources)
        generation = publish_artifact_generation(output_root, generation_id)
        _validate_snapshot(strategy_dir, generation)
        pointer = _read_payload(current_pointer_path(output_root))
        yield PreparedWebCacheGeneration(strategy_dir, generation, pointer, meta)


def install_prepared_web_cache(prepared: PreparedWebCacheGeneration) -> WebCacheSnapshot:
    """Install the private generation and its pointer under the caller's strategy output lock."""
    strategy_dir = prepared.strategy_dir
    generation = prepared.generation
    output_root = web_cache_output_root(strategy_dir)
    destination = output_root / generation.generation_dir.relative_to(generation.output_root)
    if destination.exists():
        raise ArtifactGenerationError(f"artifact generation is immutable and already exists: {destination}")
    activation_id = uuid4().hex
    attempt = _latest_attempt_payload(
        generation_id=generation.generation_id,
        meta=prepared.meta,
        activated=True,
        current_generation_id=generation.generation_id,
        activation_id=activation_id,
    )
    pointer = {
        **prepared.pointer,
        "activated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "activation_id": activation_id,
        "latest_attempt": attempt,
    }
    identity = _pointer_identity(pointer)
    if identity[3] != generation.generation_id:
        raise ArtifactGenerationError("prepared Web cache generation identity mismatch")
    cache_key = _strategy_cache_key(strategy_dir)
    snapshot = WebCacheSnapshot(
        strategy_dir=strategy_dir, generation=replace(generation, output_root=output_root, generation_dir=destination)
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    generation.generation_dir.replace(destination)
    try:
        _write_json_atomic(web_cache_current_pointer_path(strategy_dir), pointer)
    except Exception as exc:
        try:
            destination.replace(generation.generation_dir)
        except OSError as rollback_error:
            exc.add_note(f"could not move uncommitted Web cache generation back to staging: {rollback_error}")
        raise
    with _VALIDATED_CURRENT_SNAPSHOTS_LOCK:
        _VALIDATED_CURRENT_SNAPSHOTS[cache_key] = _ValidatedCurrentSnapshot(identity, snapshot)
    try:
        _write_json_atomic(web_cache_latest_attempt_pointer_path(strategy_dir), attempt)
    except OSError as exc:
        _LOGGER.warning("Could not mirror committed Web cache attempt %s: %s", generation.generation_id, exc)
    return snapshot


def _resolve_current_web_cache_with_pointer(
    strategy_dir: Path, *, force_validate: bool = False
) -> tuple[WebCacheSnapshot, dict[str, Any]]:
    strategy_path = Path(strategy_dir)
    cache_key = _strategy_cache_key(strategy_path)
    for _attempt in range(3):
        pointer = _read_current_pointer(strategy_path)
        identity = _pointer_identity(pointer)
        if not force_validate:
            with _VALIDATED_CURRENT_SNAPSHOTS_LOCK:
                cached = _VALIDATED_CURRENT_SNAPSHOTS.get(cache_key)
            if cached is not None and cached.pointer_identity == identity:
                return cached.snapshot, pointer
        try:
            generation = resolve_current_generation(web_cache_output_root(strategy_path))
            snapshot = _validate_snapshot(strategy_path, generation)
            pointer = _read_current_pointer(strategy_path)
            after = _pointer_identity(pointer)
        except Exception:
            invalidate_web_cache_snapshot_cache(strategy_path)
            raise
        if after != identity or snapshot.generation_id != identity[3]:
            invalidate_web_cache_snapshot_cache(strategy_path)
            continue
        with _VALIDATED_CURRENT_SNAPSHOTS_LOCK:
            _VALIDATED_CURRENT_SNAPSHOTS[cache_key] = _ValidatedCurrentSnapshot(after, snapshot)
        return snapshot, pointer
    raise ArtifactGenerationError("current generation changed repeatedly during validation")


def resolve_current_web_cache(strategy_dir: Path, *, force_validate: bool = False) -> WebCacheSnapshot:
    return _resolve_current_web_cache_with_pointer(strategy_dir, force_validate=force_validate)[0]


def _validate_attempt_pointer(pointer: dict[str, Any]) -> dict[str, Any]:
    if pointer.get("artifact_type") != "web_cache_latest_attempt":
        raise ArtifactGenerationError("latest Web cache attempt pointer has an invalid artifact_type")
    if pointer.get("schema_version") != WEB_CACHE_ATTEMPT_SCHEMA_VERSION:
        raise ArtifactGenerationError("latest Web cache attempt pointer schema is unsupported")
    if pointer.get("release_id") != WEB_CACHE_RELEASE_ID:
        raise ArtifactGenerationError("latest Web cache attempt pointer release is unsupported")
    return pointer


def _read_latest_attempt_for_pointer(strategy_dir: Path, current: Mapping[str, Any]) -> dict[str, Any] | None:
    embedded = current.get("latest_attempt")
    committed = _validate_attempt_pointer(embedded) if isinstance(embedded, dict) else None
    path = web_cache_latest_attempt_pointer_path(strategy_dir)
    if not path.is_file():
        return committed
    try:
        sidecar = _validate_attempt_pointer(_read_payload(path))
    except ArtifactGenerationError:
        if committed is not None:
            return committed
        raise
    if not current or (sidecar.get("current_activation_id") or "") == (current.get("activation_id") or ""):
        return sidecar
    return committed


def read_latest_web_cache_attempt_pointer(strategy_dir: Path) -> dict[str, Any] | None:
    """Read the committed attempt without opening its generation artifacts."""
    try:
        current = _read_current_pointer(strategy_dir)
        _pointer_identity(current)
    except ArtifactGenerationError:
        current = {}
    return _read_latest_attempt_for_pointer(strategy_dir, current)


def resolve_current_web_cache_with_attempt(strategy_dir: Path) -> tuple[WebCacheSnapshot, dict[str, Any]]:
    """Read a generation and the attempt belonging to its observed activation."""
    snapshot, pointer = _resolve_current_web_cache_with_pointer(strategy_dir)
    try:
        attempt = _read_latest_attempt_for_pointer(strategy_dir, pointer)
    except ArtifactGenerationError:
        attempt = None
    return snapshot, attempt or {}


def resolve_latest_web_cache_attempt(strategy_dir: Path) -> tuple[WebCacheSnapshot, dict[str, Any]] | None:
    pointer = read_latest_web_cache_attempt_pointer(strategy_dir)
    if pointer is None:
        return None
    generation_id = str(pointer.get("generation_id") or "")
    snapshot = resolve_web_cache_generation(strategy_dir, generation_id)
    return snapshot, pointer


def resolve_web_cache_generation(strategy_dir: Path, generation_id: str) -> WebCacheSnapshot:
    generation = resolve_generation(web_cache_output_root(strategy_dir), generation_id)
    return _validate_snapshot(Path(strategy_dir), generation)


def activate_web_cache_generation(strategy_dir: Path, generation_id: str) -> WebCacheSnapshot:
    with output_run_lock(Path(strategy_dir), run_id=str(generation_id), purpose="web_cache_activate"):
        output_root = web_cache_output_root(strategy_dir)
        generation = resolve_generation(output_root, generation_id)
        snapshot = _validate_snapshot(Path(strategy_dir), generation)
        try:
            attempt = read_latest_web_cache_attempt_pointer(strategy_dir)
        except ArtifactGenerationError:
            attempt = None
        activate_generation(
            output_root, generation_id, pointer_metadata={"activation_id": uuid4().hex, "latest_attempt": attempt}
        )
        _cache_validated_current_snapshot(strategy_dir, snapshot)
        return snapshot


def list_web_cache_generations(strategy_dir: Path) -> tuple[str, ...]:
    return list_ready_generations(web_cache_output_root(strategy_dir))


def clear_web_cache_generations(strategy_dir: Path) -> bool:
    with output_run_lock(Path(strategy_dir), purpose="web_cache_clear"):
        root = web_cache_output_root(strategy_dir)
        invalidate_web_cache_snapshot_cache(strategy_dir)
        if not root.is_dir():
            return False
        shutil.rmtree(root)
        return True


__all__ = [
    "WEB_CACHE_ARTIFACT_SPECS",
    "WEB_CACHE_ATTEMPT_SCHEMA_VERSION",
    "WEB_CACHE_LAYOUT_VERSION",
    "WEB_CACHE_LATEST_ATTEMPT_FILE",
    "WEB_CACHE_RELEASE_ID",
    "WebCacheArtifactSpec",
    "WebCacheSnapshot",
    "activate_web_cache_generation",
    "clear_web_cache_generations",
    "invalidate_web_cache_snapshot_cache",
    "list_web_cache_generations",
    "publish_web_cache_generation",
    "resolve_current_web_cache",
    "resolve_current_web_cache_with_attempt",
    "resolve_latest_web_cache_attempt",
    "resolve_web_cache_generation",
    "web_cache_current_pointer_path",
    "web_cache_latest_attempt_pointer_path",
    "web_cache_output_root",
]
