"""Immutable schema-v2 generations for strategy-library Web caches."""

from __future__ import annotations

import json
import logging
import os
import shutil
import tempfile
import threading
from collections import OrderedDict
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
from core.contracts.artifacts import ARTIFACT_SCHEMA_VERSION
from core.runtime.output_lock import output_run_lock
from web.cache.contracts import manifest_entries as _manifest_entries
from web.cache.contracts import meta_error
from web.cache.contracts import meta_status as _meta_status
from web.cache.contracts import read_payload as _read_payload
from web.cache.contracts import validate_payload as _validate_payload
from web.library.analysis import full_curve_annualized_return
from web.library.cache_identity import _cached_meta_window

WEB_CACHE_LAYOUT_VERSION = 1
WEB_CACHE_RELEASE_ID = f"v{WEB_CACHE_LAYOUT_VERSION}-schema-v{ARTIFACT_SCHEMA_VERSION}"
WEB_CACHE_OUTPUT_DIR = "web_cache"
WEB_CACHE_ARTIFACT_DIR = "cache"
WEB_CACHE_LATEST_ATTEMPT_FILE = "latest_attempt.json"
WEB_CACHE_ATTEMPT_SCHEMA_VERSION = 1
_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class WebCachePointerIdentity:
    generation_id: str
    manifest_sha256: str
    activation_id: str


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
    annualized_return: float | None = None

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
class WebCacheState:
    """Current generation and latest attempt observed at the same activation."""

    snapshot: WebCacheSnapshot | None
    has_pointer: bool
    current_error: str
    latest_attempt: dict[str, Any]
    attempt_error: str = ""

    def generation_fields(self) -> dict[str, Any]:
        snapshot = self.snapshot
        summary = snapshot.manifest.get("summary") if snapshot is not None else None
        summary = summary if isinstance(summary, dict) else {}
        return {
            "ok": snapshot is not None,
            "has_pointer": self.has_pointer,
            "generation_id": snapshot.generation_id if snapshot is not None else "",
            "cache_dir": str(snapshot.cache_dir) if snapshot is not None else "",
            "artifact_count": int(summary.get("artifact_count") or 0),
            "size_bytes": int(summary.get("size_bytes") or 0),
            "error": self.current_error,
        }

    def attempt_fields(self) -> dict[str, Any]:
        attempt = self.latest_attempt
        return {
            "latest_attempt_generation_id": str(attempt.get("generation_id") or ""),
            "latest_attempt_status": str(attempt.get("status") or ""),
            "latest_attempt_error": str(attempt.get("error") or self.attempt_error),
            "latest_attempt_activated": bool(attempt.get("activated")),
            "latest_attempt_evaluation_id": str(attempt.get("evaluation_id") or ""),
            "latest_attempt_evaluation_context_id": str(attempt.get("evaluation_context_id") or ""),
            "latest_attempt_run_kind": str(attempt.get("run_kind") or ""),
        }


@dataclass(frozen=True, slots=True)
class PreparedWebCacheGeneration:
    strategy_dir: Path
    generation: GenerationSnapshot
    pointer: dict[str, Any]
    meta: dict[str, Any]
    annualized_return: float | None = None


@dataclass(frozen=True, slots=True)
class _ValidatedCurrentSnapshot:
    manifest_sha256: str
    snapshot: WebCacheSnapshot


_VALIDATED_CURRENT_SNAPSHOTS: OrderedDict[Path, _ValidatedCurrentSnapshot] = OrderedDict()
_VALIDATED_CURRENT_SNAPSHOT_LIMIT = 256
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
    return WebCachePointerIdentity(generation_id, manifest_sha256, str(pointer.get("activation_id") or ""))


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
    try:
        pointer = _read_current_pointer(strategy_dir)
        if _pointer_identity(pointer) != expected:
            return False
    except ArtifactGenerationError:
        return False
    try:
        attempt = _read_latest_attempt_for_pointer(strategy_dir, pointer)
        if attempt is not None and attempt is pointer.get("latest_attempt"):
            _write_json_atomic(web_cache_latest_attempt_pointer_path(strategy_dir), attempt)
    except (ArtifactGenerationError, OSError) as exc:
        _LOGGER.warning("Could not preserve the latest attempt while hiding %s: %s", expected.generation_id, exc)
    web_cache_current_pointer_path(strategy_dir).unlink()
    invalidate_web_cache_snapshot_cache(strategy_dir)
    return True


def _cache_validated_current_snapshot(strategy_dir: Path, snapshot: WebCacheSnapshot) -> None:
    identity = _current_pointer_identity(strategy_dir)
    if identity.generation_id != snapshot.generation_id:
        raise ArtifactGenerationError("current generation changed during validation")
    _remember_validated_snapshot(_strategy_cache_key(strategy_dir), identity.manifest_sha256, snapshot)


def _remember_validated_snapshot(cache_key: Path, manifest_sha256: str, snapshot: WebCacheSnapshot) -> None:
    with _VALIDATED_CURRENT_SNAPSHOTS_LOCK:
        _VALIDATED_CURRENT_SNAPSHOTS[cache_key] = _ValidatedCurrentSnapshot(manifest_sha256, snapshot)
        _VALIDATED_CURRENT_SNAPSHOTS.move_to_end(cache_key)
        if len(_VALIDATED_CURRENT_SNAPSHOTS) > _VALIDATED_CURRENT_SNAPSHOT_LIMIT:
            _VALIDATED_CURRENT_SNAPSHOTS.popitem(last=False)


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
    end_time = ""
    annualized_return = None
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
            end_time = _cached_meta_window(payload)["end_time"]
        elif spec.filename in {"net_value.json", "benchmark.json"}:
            curve_dates[spec.filename] = payload["dates"]
            if spec.filename == "net_value.json" and status in {"completed", "no_signal"}:
                annualized_return = full_curve_annualized_return(
                    payload["dates"], payload["net_value"], end_time=end_time
                )
        del payload

    _validate_curve_artifacts(status, curve_dates)
    return WebCacheSnapshot(Path(strategy_dir), generation, annualized_return)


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
        "error": meta_error(meta),
        "activated": activated,
        "current_generation_id": current_generation_id,
        "current_activation_id": activation_id,
        "evaluation_id": str(meta.get("evaluation_id") or evaluation.get("id") or ""),
        "evaluation_context_id": str(meta.get("evaluation_context_id") or evaluation.get("context_id") or ""),
        "run_kind": str(evaluation.get("run_kind") or ""),
        "recorded_at": datetime.now().isoformat(timespec="seconds"),
    }


def publish_web_cache_generation(
    strategy_dir: Path, generation_id: str, source_dir: Path, *, activate: bool = True
) -> WebCacheSnapshot:
    """Publish one generation while excluding concurrent clear/replace calls."""
    strategy_dir = Path(strategy_dir)
    with (
        output_run_lock(strategy_dir, run_id=str(generation_id), purpose="web_cache_publish"),
        prepare_web_cache_generation(strategy_dir, generation_id, source_dir) as prepared,
    ):
        return install_prepared_web_cache(prepared, activate=activate)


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
        snapshot = _validate_snapshot(strategy_dir, generation)
        pointer = _read_payload(current_pointer_path(output_root))
        yield PreparedWebCacheGeneration(strategy_dir, generation, pointer, meta, snapshot.annualized_return)


def install_prepared_web_cache(prepared: PreparedWebCacheGeneration, *, activate: bool = True) -> WebCacheSnapshot:
    """Install a validated generation under the caller's strategy output lock."""
    strategy_dir = prepared.strategy_dir
    generation = prepared.generation
    output_root = web_cache_output_root(strategy_dir)
    destination = output_root / generation.generation_dir.relative_to(generation.output_root)
    if destination.exists():
        raise ArtifactGenerationError(f"artifact generation is immutable and already exists: {destination}")
    identity = _pointer_identity(prepared.pointer)
    if identity.generation_id != generation.generation_id:
        raise ArtifactGenerationError("prepared Web cache generation identity mismatch")
    current = (
        replace(identity, activation_id=uuid4().hex) if activate else read_web_cache_pointer_identity(strategy_dir)
    )
    attempt = _latest_attempt_payload(
        generation_id=generation.generation_id,
        meta=prepared.meta,
        activated=activate,
        current_generation_id=current.generation_id if current is not None else "",
        activation_id=current.activation_id if current is not None else "",
    )
    commit_path, payload = web_cache_latest_attempt_pointer_path(strategy_dir), attempt
    if activate:
        commit_path = web_cache_current_pointer_path(strategy_dir)
        payload = {
            **prepared.pointer,
            "activated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "activation_id": attempt["current_activation_id"],
            "latest_attempt": attempt,
        }
    snapshot = WebCacheSnapshot(
        strategy_dir=strategy_dir,
        generation=replace(generation, output_root=output_root, generation_dir=destination),
        annualized_return=prepared.annualized_return,
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    generation.generation_dir.replace(destination)
    try:
        _write_json_atomic(commit_path, payload)
    except Exception as exc:
        try:
            destination.replace(generation.generation_dir)
        except OSError as rollback_error:
            exc.add_note(f"could not move uncommitted Web cache generation back to staging: {rollback_error}")
        raise
    if activate:
        _remember_validated_snapshot(_strategy_cache_key(strategy_dir), identity.manifest_sha256, snapshot)
    return snapshot


def _resolve_web_cache_snapshot(
    strategy_dir: Path, pointer: dict[str, Any], identity: WebCachePointerIdentity, *, force_validate: bool
) -> WebCacheSnapshot:
    cache_key = _strategy_cache_key(strategy_dir)
    if not force_validate:
        with _VALIDATED_CURRENT_SNAPSHOTS_LOCK:
            cached = _VALIDATED_CURRENT_SNAPSHOTS.get(cache_key)
            if (
                cached is not None
                and cached.snapshot.generation_id == identity.generation_id
                and cached.manifest_sha256 == identity.manifest_sha256
            ):
                _VALIDATED_CURRENT_SNAPSHOTS.move_to_end(cache_key)
                return cached.snapshot
    try:
        generation = resolve_current_generation(web_cache_output_root(strategy_dir), pointer=pointer)
        snapshot = _validate_snapshot(strategy_dir, generation)
    except Exception:
        invalidate_web_cache_snapshot_cache(strategy_dir)
        raise
    _remember_validated_snapshot(cache_key, identity.manifest_sha256, snapshot)
    return snapshot


def resolve_current_web_cache(strategy_dir: Path, *, force_validate: bool = False) -> WebCacheSnapshot:
    strategy_path = Path(strategy_dir)
    pointer = _read_current_pointer(strategy_path)
    return _resolve_web_cache_snapshot(
        strategy_path, pointer, _pointer_identity(pointer), force_validate=force_validate
    )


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
    if not current:
        return sidecar
    if sidecar.get("activated"):
        return committed
    activation_id = current.get("activation_id") or ""
    if (sidecar.get("current_activation_id") or "") != activation_id:
        return committed
    if not activation_id and sidecar.get("current_generation_id") != current.get("generation_id"):
        return committed
    return sidecar


def read_latest_web_cache_attempt_pointer(strategy_dir: Path) -> dict[str, Any] | None:
    """Read the committed attempt without opening its generation artifacts."""
    try:
        current = _read_current_pointer(strategy_dir)
        _pointer_identity(current)
    except ArtifactGenerationError:
        current = {}
    return _read_latest_attempt_for_pointer(strategy_dir, current)


def read_web_cache_state(strategy_dir: Path, *, force_validate: bool = False) -> WebCacheState:
    """Read one activation. Management callers can verify both generations on disk."""
    strategy_dir = Path(strategy_dir)
    pointer_path = web_cache_current_pointer_path(strategy_dir)
    for _ in range(3):
        snapshot = None
        identity = None
        pointer: dict[str, Any] = {}
        current_error = ""
        try:
            pointer = _read_current_pointer(strategy_dir)
            identity = _pointer_identity(pointer)
            snapshot = _resolve_web_cache_snapshot(strategy_dir, pointer, identity, force_validate=force_validate)
        except (ArtifactGenerationError, OSError) as exc:
            current_error = str(exc)
        has_pointer = bool(pointer) or pointer_path.is_file()

        attempt = None
        attempt_error = ""
        try:
            attempt = _read_latest_attempt_for_pointer(strategy_dir, pointer if identity is not None else {})
            if force_validate and attempt is not None:
                generation_id = str(attempt.get("generation_id") or "")
                if snapshot is None or generation_id != snapshot.generation_id:
                    resolve_web_cache_generation(strategy_dir, generation_id)
        except (ArtifactGenerationError, OSError) as exc:
            attempt = None
            attempt_error = str(exc)

        # A first activation or a prune can race an unreadable/missing current generation.
        if snapshot is None and (has_pointer or attempt or attempt_error):
            if read_web_cache_pointer_identity(strategy_dir) != identity:
                continue
        return WebCacheState(snapshot, has_pointer, current_error, attempt or {}, attempt_error)
    return WebCacheState(None, pointer_path.is_file(), "current generation changed repeatedly", {})


def resolve_web_cache_generation(
    strategy_dir: Path, generation_id: str, *, reuse_validated_current: bool = False
) -> WebCacheSnapshot:
    if reuse_validated_current:
        try:
            pointer = _read_current_pointer(strategy_dir)
            identity = _pointer_identity(pointer)
        except ArtifactGenerationError:
            pass  # A retained generation can outlive the current pointer.
        else:
            if identity.generation_id == generation_id:
                return _resolve_web_cache_snapshot(strategy_dir, pointer, identity, force_validate=False)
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
    "WebCacheState",
    "activate_web_cache_generation",
    "clear_web_cache_generations",
    "invalidate_web_cache_snapshot_cache",
    "list_web_cache_generations",
    "publish_web_cache_generation",
    "read_web_cache_state",
    "resolve_current_web_cache",
    "resolve_web_cache_generation",
    "web_cache_current_pointer_path",
    "web_cache_latest_attempt_pointer_path",
    "web_cache_output_root",
]
