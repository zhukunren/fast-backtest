"""Domain-neutral immutable generation publication primitives."""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
from types import MappingProxyType
from typing import Any
from uuid import uuid4

from core.constants import GENERATION_PROTOCOL_VERSION


_GENERATION_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
_RELEASE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.+-]{0,127}$")


class GenerationError(RuntimeError):
    """An immutable generation is malformed, stale, or outside its owner."""


@dataclass(frozen=True, slots=True)
class ArtifactSpec:
    filename: str
    catalog_key: str
    required: bool = True

    def __post_init__(self) -> None:
        filename = str(self.filename).strip()
        if not filename or Path(filename).name != filename or filename in {".", ".."}:
            raise ValueError("artifact filename must be one confined basename")
        if not str(self.catalog_key).strip():
            raise ValueError("artifact catalog_key is required")
        object.__setattr__(self, "filename", filename)


@dataclass(frozen=True, slots=True)
class GenerationSnapshot:
    owner_dir: Path
    release_id: str
    generation_id: str
    generation_dir: Path
    manifest: Mapping[str, Any]

    def artifact_path(self, filename: str) -> Path:
        name = str(filename).strip()
        if Path(name).name != name:
            raise GenerationError("artifact path must be one confined basename")
        path = (self.generation_dir / "artifacts" / name).resolve()
        try:
            path.relative_to((self.generation_dir / "artifacts").resolve())
        except ValueError as exc:
            raise GenerationError("artifact path escapes generation") from exc
        return path


PayloadValidator = Callable[[ArtifactSpec, Mapping[str, Any]], None]


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _integrity_matches(data: bytes, *, expected_sha256: object, expected_size: object) -> bool:
    """Accept exact bytes plus Git-safe LF/CRLF normalization variants."""
    normalized = data.replace(b"\r\n", b"\n")
    variants = (data, normalized, normalized.replace(b"\n", b"\r\n"))
    return any(
        _sha256_bytes(candidate) == expected_sha256 and len(candidate) == expected_size
        for candidate in variants
    )


def _read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise GenerationError(f"cannot read JSON artifact {path.name}: {exc}") from exc
    if not isinstance(payload, dict):
        raise GenerationError(f"JSON artifact must contain an object: {path.name}")
    return payload


def _atomic_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.{uuid4().hex}.tmp")
    try:
        temporary.write_text(
            json.dumps(dict(payload), ensure_ascii=True, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


class GenerationStore:
    """Publish and validate one domain's immutable generation tree."""

    def __init__(
        self,
        owner_dir: str | Path,
        *,
        release_id: str,
        artifact_specs: Sequence[ArtifactSpec],
        payload_validator: PayloadValidator,
    ) -> None:
        owner = Path(owner_dir).resolve()
        release = str(release_id).strip()
        if not _RELEASE_ID_RE.fullmatch(release):
            raise ValueError("release_id contains unsupported characters")
        specs = tuple(artifact_specs)
        by_name = {spec.filename: spec for spec in specs}
        if not specs or len(by_name) != len(specs):
            raise ValueError("artifact specs must be non-empty with unique filenames")
        self.owner_dir = owner
        self.release_id = release
        self.artifact_specs = MappingProxyType(by_name)
        self._payload_validator = payload_validator

    @property
    def cache_root(self) -> Path:
        return self.owner_dir / "web_cache"

    @property
    def generations_root(self) -> Path:
        return self.cache_root / "artifact_generations" / self.release_id / "generations"

    @property
    def current_pointer_path(self) -> Path:
        return self.cache_root / "current.json"

    @property
    def latest_attempt_path(self) -> Path:
        return self.cache_root / "latest_attempt.json"

    def _validate_generation_id(self, generation_id: str) -> str:
        selected = str(generation_id).strip()
        if not _GENERATION_ID_RE.fullmatch(selected):
            raise GenerationError("generation_id contains unsupported characters")
        return selected

    def _generation_dir(self, generation_id: str) -> Path:
        selected = self._validate_generation_id(generation_id)
        path = (self.generations_root / selected).resolve()
        try:
            path.relative_to(self.generations_root.resolve())
        except ValueError as exc:
            raise GenerationError("generation path escapes release root") from exc
        return path

    def _record_attempt(
        self,
        generation_id: str,
        *,
        status: str,
        activated: bool,
        error: str = "",
    ) -> None:
        _atomic_json(
            self.latest_attempt_path,
            {
                "schema_version": 1,
                "release_id": self.release_id,
                "generation_id": str(generation_id),
                "status": str(status),
                "activated": bool(activated),
                "error": str(error),
            },
        )

    def publish(
        self,
        generation_id: str,
        source_dir: str | Path,
        *,
        activate: bool = True,
    ) -> GenerationSnapshot:
        selected = self._validate_generation_id(generation_id)
        source = Path(source_dir).resolve()
        try:
            if not source.is_dir():
                raise GenerationError(f"generation source directory does not exist: {source}")
            source_files = tuple(sorted((path for path in source.iterdir() if path.is_file()), key=lambda path: path.name.casefold()))
            unknown = sorted({path.name for path in source_files} - set(self.artifact_specs), key=str.casefold)
            if unknown:
                raise GenerationError(f"generation source contains unsupported artifacts: {unknown}")
            missing = sorted(
                spec.filename
                for spec in self.artifact_specs.values()
                if spec.required and not (source / spec.filename).is_file()
            )
            if missing:
                raise GenerationError(f"generation source is missing required artifacts: {missing}")
            destination = self._generation_dir(selected)
            if destination.exists():
                raise GenerationError(f"generation is immutable and already exists: {selected}")
            self.generations_root.mkdir(parents=True, exist_ok=True)
            staging = self.generations_root / f".{selected}.{uuid4().hex}.staging"
            artifacts_dir = staging / "artifacts"
            artifacts_dir.mkdir(parents=True, exist_ok=False)
            entries: list[dict[str, Any]] = []
            try:
                for filename, spec in sorted(self.artifact_specs.items(), key=lambda item: item[0].casefold()):
                    source_path = source / filename
                    if not source_path.is_file():
                        continue
                    payload = _read_json(source_path)
                    self._payload_validator(spec, payload)
                    data = source_path.read_bytes()
                    target = artifacts_dir / filename
                    target.write_bytes(data)
                    entries.append(
                        {
                            "filename": filename,
                            "catalog_key": spec.catalog_key,
                            "required": spec.required,
                            "sha256": _sha256_bytes(data),
                            "size_bytes": len(data),
                        }
                    )
                manifest = {
                    "protocol_version": GENERATION_PROTOCOL_VERSION,
                    "release_id": self.release_id,
                    "generation_id": selected,
                    "artifacts": entries,
                }
                manifest_bytes = (
                    json.dumps(manifest, ensure_ascii=True, indent=2, sort_keys=True) + "\n"
                ).encode("utf-8")
                (staging / "manifest.json").write_bytes(manifest_bytes)
                (staging / "READY.json").write_text(
                    json.dumps(
                        {
                            "protocol_version": GENERATION_PROTOCOL_VERSION,
                            "release_id": self.release_id,
                            "generation_id": selected,
                            "manifest_sha256": _sha256_bytes(manifest_bytes),
                        },
                        ensure_ascii=True,
                        indent=2,
                        sort_keys=True,
                    )
                    + "\n",
                    encoding="utf-8",
                )
                os.replace(staging, destination)
            except Exception:
                shutil.rmtree(staging, ignore_errors=True)
                raise
            snapshot = self.resolve(selected)
            if activate:
                self.activate(selected)
            self._record_attempt(selected, status="completed", activated=activate)
            return snapshot
        except Exception as exc:
            try:
                self._record_attempt(selected, status="failed", activated=False, error=str(exc))
            except OSError:
                pass
            if isinstance(exc, GenerationError):
                raise
            raise GenerationError(f"generation publication failed: {exc}") from exc

    def resolve(self, generation_id: str) -> GenerationSnapshot:
        selected = self._validate_generation_id(generation_id)
        directory = self._generation_dir(selected)
        manifest_path = directory / "manifest.json"
        ready_path = directory / "READY.json"
        if not manifest_path.is_file() or not ready_path.is_file():
            raise GenerationError(f"generation is not READY: {selected}")
        manifest = _read_json(manifest_path)
        ready = _read_json(ready_path)
        manifest_bytes = manifest_path.read_bytes()
        expected_ready = {
            "protocol_version": GENERATION_PROTOCOL_VERSION,
            "release_id": self.release_id,
            "generation_id": selected,
            "manifest_sha256": _sha256_bytes(manifest_bytes),
        }
        if ready != expected_ready:
            raise GenerationError("READY identity does not match generation manifest")
        if manifest.get("protocol_version") != GENERATION_PROTOCOL_VERSION:
            raise GenerationError("generation protocol version is unsupported")
        if manifest.get("release_id") != self.release_id or manifest.get("generation_id") != selected:
            raise GenerationError("generation identity does not match its release")
        self._validate_artifacts(directory, manifest)
        return GenerationSnapshot(
            owner_dir=self.owner_dir,
            release_id=self.release_id,
            generation_id=selected,
            generation_dir=directory,
            manifest=MappingProxyType(manifest),
        )

    def _validate_artifacts(self, directory: Path, manifest: Mapping[str, Any]) -> None:
        raw_entries = manifest.get("artifacts")
        if not isinstance(raw_entries, list):
            raise GenerationError("generation manifest artifacts must be a list")
        entries: dict[str, Mapping[str, Any]] = {}
        for entry in raw_entries:
            if not isinstance(entry, Mapping):
                raise GenerationError("generation manifest artifact entry must be an object")
            filename = str(entry.get("filename") or "")
            if filename in entries:
                raise GenerationError(f"duplicate generation artifact: {filename}")
            entries[filename] = entry
        unknown = sorted(set(entries) - set(self.artifact_specs), key=str.casefold)
        if unknown:
            raise GenerationError(f"generation manifest contains unsupported artifacts: {unknown}")
        for filename, spec in self.artifact_specs.items():
            entry = entries.get(filename)
            if entry is None:
                if spec.required:
                    raise GenerationError(f"required generation artifact is missing: {filename}")
                continue
            if entry.get("catalog_key") != spec.catalog_key or bool(entry.get("required")) != spec.required:
                raise GenerationError(f"generation artifact catalog mismatch: {filename}")
            artifact = directory / "artifacts" / filename
            if not artifact.is_file():
                raise GenerationError(f"generation artifact file is missing: {filename}")
            data = artifact.read_bytes()
            if not _integrity_matches(
                data,
                expected_sha256=entry.get("sha256"),
                expected_size=entry.get("size_bytes"),
            ):
                raise GenerationError(f"generation artifact integrity mismatch: {filename}")
            payload = _read_json(artifact)
            self._payload_validator(spec, payload)

    def activate(self, generation_id: str) -> GenerationSnapshot:
        snapshot = self.resolve(generation_id)
        manifest_sha256 = _sha256_bytes((snapshot.generation_dir / "manifest.json").read_bytes())
        _atomic_json(
            self.current_pointer_path,
            {
                "protocol_version": GENERATION_PROTOCOL_VERSION,
                "release_id": self.release_id,
                "generation_id": snapshot.generation_id,
                "manifest_sha256": manifest_sha256,
            },
        )
        return snapshot

    def resolve_current(self) -> GenerationSnapshot:
        pointer = _read_json(self.current_pointer_path)
        if pointer.get("protocol_version") != GENERATION_PROTOCOL_VERSION:
            raise GenerationError("current pointer protocol version is unsupported")
        if pointer.get("release_id") != self.release_id:
            raise GenerationError("current pointer belongs to another release")
        snapshot = self.resolve(str(pointer.get("generation_id") or ""))
        actual_hash = _sha256_bytes((snapshot.generation_dir / "manifest.json").read_bytes())
        if pointer.get("manifest_sha256") != actual_hash:
            raise GenerationError("current pointer manifest identity is stale")
        return snapshot

    def latest_attempt(self) -> dict[str, Any] | None:
        if not self.latest_attempt_path.is_file():
            return None
        payload = _read_json(self.latest_attempt_path)
        if payload.get("release_id") != self.release_id:
            raise GenerationError("latest attempt belongs to another release")
        return payload

    def list_ready(self) -> tuple[str, ...]:
        if not self.generations_root.is_dir():
            return ()
        names = [path.name for path in self.generations_root.iterdir() if path.is_dir() and not path.name.startswith(".")]
        ready = []
        for name in sorted(names, key=str.casefold):
            try:
                self.resolve(name)
            except GenerationError:
                continue
            ready.append(name)
        return tuple(ready)


__all__ = [
    "ArtifactSpec",
    "GENERATION_PROTOCOL_VERSION",
    "GenerationError",
    "GenerationSnapshot",
    "GenerationStore",
]
