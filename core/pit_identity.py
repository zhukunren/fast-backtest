"""Stable identities and fail-closed loading rules for PIT data snapshots."""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

PIT_IDENTITY_SCHEMA_VERSION = 1
_MANIFEST_NAMES = ("manifest.json", "pit_manifest.json")
_VOLATILE_KEYS = frozenset(
    {
        "created_at",
        "created_at_utc",
        "updated_at",
        "updated_at_utc",
        "generated_at",
        "activated_at",
        "activated_at_utc",
        "path",
        "manifest_path",
        "provenance",
        "identity_hash",
        "manifest_sha256",
    }
)
_ROOT_KEYS = ("pit_snapshot_root", "snapshot_root", "pit_root", "data_snapshot_root")
_ID_KEYS = ("pit_snapshot_id", "snapshot_id", "dataset_id")
_VERSION_KEYS = ("pit_snapshot_version", "snapshot_version", "version")


class PitIdentityError(RuntimeError):
    """Raised when an explicitly selected PIT snapshot is unusable."""


def _json_safe(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, Mapping):
        return {
            str(key): _json_safe(item) for key, item in sorted(value.items(), key=lambda item: str(item[0]).casefold())
        }
    if isinstance(value, (list, tuple, set, frozenset)):
        values = [_json_safe(item) for item in value]
        if isinstance(value, (set, frozenset)):
            values.sort(key=lambda item: json.dumps(item, ensure_ascii=True, sort_keys=True, default=str))
        return values
    return value


def _stable_hash(value: Any) -> str:
    encoded = json.dumps(
        _json_safe(value), ensure_ascii=True, sort_keys=True, separators=(",", ":"), default=str
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _strip_volatile(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {
            str(key): _strip_volatile(item)
            for key, item in sorted(value.items(), key=lambda item: str(item[0]).casefold())
            if str(key).casefold() not in _VOLATILE_KEYS
        }
    if isinstance(value, (list, tuple)):
        return [_strip_volatile(item) for item in value]
    if isinstance(value, Path):
        return str(value)
    return value


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        raise PitIdentityError(f"PIT dataset file cannot be read: {path}: {exc}") from exc
    return digest.hexdigest()


def _first_value(mapping: Mapping[str, Any], keys: tuple[str, ...]) -> str:
    for key in keys:
        value = str(mapping.get(key) or "").strip()
        if value:
            return value
    return ""


def _configured_pit_values(cfg: Any | None) -> tuple[str, str, str]:
    """Return explicit root, snapshot id and version without enabling defaults."""
    objects: list[Any] = []
    if cfg is not None:
        objects.append(cfg)
        for name in ("pit", "pit_data", "data_identity"):
            nested = getattr(cfg, name, None)
            if nested is not None:
                objects.append(nested)
        panel = getattr(cfg, "panel", None)
        if panel is not None:
            objects.append(panel)

    root = ""
    snapshot_id = ""
    version = ""
    for obj in objects:
        if isinstance(obj, Mapping):
            root = root or _first_value(obj, _ROOT_KEYS)
            snapshot_id = snapshot_id or _first_value(obj, _ID_KEYS)
            version = version or _first_value(obj, _VERSION_KEYS)
        else:
            root = root or _first_value({key: getattr(obj, key, "") for key in _ROOT_KEYS}, _ROOT_KEYS)
            snapshot_id = snapshot_id or _first_value({key: getattr(obj, key, "") for key in _ID_KEYS}, _ID_KEYS)
            version = version or _first_value({key: getattr(obj, key, "") for key in _VERSION_KEYS}, _VERSION_KEYS)

    root = root or str(os.environ.get("PIT_SNAPSHOT_ROOT") or "").strip()
    snapshot_id = snapshot_id or str(os.environ.get("PIT_SNAPSHOT_ID") or "").strip()
    version = version or str(os.environ.get("PIT_SNAPSHOT_VERSION") or "").strip()
    return root, snapshot_id, version


def _safe_child(base: Path, raw_path: str, *, label: str) -> Path:
    relative = Path(str(raw_path or "").strip())
    if not str(relative) or relative.is_absolute():
        raise PitIdentityError(f"PIT {label} path must be a relative file path")
    candidate = (base / relative).resolve()
    try:
        candidate.relative_to(base.resolve())
    except ValueError as exc:
        raise PitIdentityError(f"PIT {label} path escapes snapshot root: {raw_path!r}") from exc
    return candidate


def _manifest_location(root: Path, *, snapshot_id: str = "") -> tuple[Path, Path, dict[str, Any]]:
    """Resolve a root/current pointer to ``(manifest, dataset_base, pointer)``."""
    root = root.expanduser().resolve()
    if root.is_file():
        return root, root.parent, {}
    if not root.is_dir():
        raise PitIdentityError(f"PIT snapshot root does not exist: {root}")

    pointer: dict[str, Any] = {}
    pointer_path = root / "current.json"
    # Explicit versions are independent of the mutable current pointer,
    # including its manifest hint, hash and validity.
    if not snapshot_id and pointer_path.is_file():
        try:
            payload = json.loads(pointer_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise PitIdentityError(f"PIT current pointer is invalid: {pointer_path}: {exc}") from exc
        if not isinstance(payload, dict):
            raise PitIdentityError(f"PIT current pointer must be an object: {pointer_path}")
        pointer = payload

    selected_id = str(snapshot_id or pointer.get("snapshot_id") or pointer.get("dataset_id") or "").strip()
    manifest_hint = str(pointer.get("manifest_path") or "").strip()
    if manifest_hint:
        manifest_path = _safe_child(root, manifest_hint, label="manifest")
        return manifest_path, manifest_path.parent, pointer

    if selected_id:
        candidates = (
            _safe_child(root, "versions/" + selected_id, label="snapshot"),
            _safe_child(root, selected_id, label="snapshot"),
        )
        for candidate in candidates:
            if not candidate.is_dir():
                continue
            for name in _MANIFEST_NAMES:
                manifest_path = candidate / name
                if manifest_path.is_file():
                    return manifest_path, candidate, pointer
        # A root may itself be a snapshot directory. The caller below still
        # verifies its manifest's id against the explicitly requested id.
        if not snapshot_id or not any((root / name).is_file() for name in _MANIFEST_NAMES):
            raise PitIdentityError(f"PIT snapshot version is missing: root={root} snapshot_id={selected_id!r}")

    for name in _MANIFEST_NAMES:
        manifest_path = root / name
        if manifest_path.is_file():
            return manifest_path, root, pointer
    raise PitIdentityError(f"PIT snapshot manifest is missing: {root}")


def _manifest_snapshot_id(payload: Mapping[str, Any], *, pointer: Mapping[str, Any]) -> str:
    return _first_value(payload, ("snapshot_id", "dataset_id", "id")) or _first_value(
        pointer, ("snapshot_id", "dataset_id", "id")
    )


def _manifest_version(payload: Mapping[str, Any]) -> str:
    return _first_value(payload, ("version", "snapshot_version", "version_id"))


def canonical_pit_manifest_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, Mapping):
        raise PitIdentityError("PIT snapshot manifest must be an object")
    if payload.get("schema_version") != PIT_IDENTITY_SCHEMA_VERSION:
        raise PitIdentityError(
            "PIT snapshot schema is unsupported: "
            f"expected={PIT_IDENTITY_SCHEMA_VERSION} actual={payload.get('schema_version')!r}"
        )
    snapshot_id = _manifest_snapshot_id(payload, pointer={})
    version = _manifest_version(payload)
    datasets = payload.get("datasets")
    if not snapshot_id:
        raise PitIdentityError("PIT snapshot manifest is missing snapshot_id")
    if not version:
        raise PitIdentityError("PIT snapshot manifest is missing version")
    if not isinstance(datasets, Mapping) or not datasets:
        raise PitIdentityError("PIT snapshot manifest datasets must be a non-empty object")
    normalized = _strip_volatile(payload)
    if not isinstance(normalized, dict):
        raise PitIdentityError("PIT snapshot manifest cannot be normalized")
    normalized["snapshot_id"] = snapshot_id
    normalized["version"] = version
    normalized["datasets"] = {
        str(name): _strip_volatile(value)
        for name, value in sorted(datasets.items(), key=lambda item: str(item[0]).casefold())
    }
    return _json_safe(normalized)


def pit_snapshot_identity(payload: Mapping[str, Any], *, pointer: Mapping[str, Any] | None = None) -> dict[str, Any]:
    pointer = pointer if isinstance(pointer, Mapping) else {}
    normalized = canonical_pit_manifest_payload(payload)
    snapshot_id = _manifest_snapshot_id(payload, pointer=pointer)
    version = _manifest_version(payload)
    if not snapshot_id:
        raise PitIdentityError("PIT snapshot identity has no snapshot_id")
    manifest_sha256 = _stable_hash(normalized)
    datasets_payload = normalized["datasets"]
    dataset_identities: dict[str, dict[str, Any]] = {}
    for raw_name, raw_dataset in datasets_payload.items():
        if not isinstance(raw_dataset, Mapping):
            raise PitIdentityError(f"PIT dataset entry must be an object: {raw_name!r}")
        declared_sha256 = str(raw_dataset.get("sha256") or raw_dataset.get("file_sha256") or "").strip().casefold()
        if len(declared_sha256) != 64:
            raise PitIdentityError(f"PIT dataset sha256 is required: {raw_name!r}")
        dataset_identity = _stable_hash(
            {"schema": PIT_IDENTITY_SCHEMA_VERSION, "name": str(raw_name), "dataset": raw_dataset}
        )
        dataset_identities[str(raw_name)] = {
            "identity_hash": dataset_identity,
            "sha256": declared_sha256,
            "rows": raw_dataset.get("rows"),
            "format": str(raw_dataset.get("format") or "").strip().casefold(),
        }
    identity_hash = _stable_hash(
        {
            "schema": PIT_IDENTITY_SCHEMA_VERSION,
            "snapshot_id": snapshot_id,
            "version": version,
            "manifest_sha256": manifest_sha256,
            "datasets": dataset_identities,
        }
    )
    declared_identity = str(payload.get("identity_hash") or "").strip().casefold()
    if declared_identity and declared_identity != identity_hash:
        raise PitIdentityError("PIT snapshot declared identity_hash does not match manifest")
    declared_manifest = str(payload.get("manifest_sha256") or "").strip().casefold()
    if declared_manifest and declared_manifest != manifest_sha256:
        raise PitIdentityError("PIT snapshot declared manifest_sha256 does not match manifest")
    return {
        "schema": PIT_IDENTITY_SCHEMA_VERSION,
        "snapshot_id": snapshot_id,
        "version": version,
        "manifest_sha256": manifest_sha256,
        "identity_hash": identity_hash,
        "datasets": dataset_identities,
        "universe_dataset": _role_dataset_identity(dataset_identities, "universe"),
        "industry_dataset": _role_dataset_identity(dataset_identities, "industry"),
        "corporate_action_dataset": _role_dataset_identity(dataset_identities, "corporate_action"),
    }


def stable_pit_snapshot_identity(value: Mapping[str, Any]) -> dict[str, Any]:
    """Drop filesystem provenance while retaining the cache identity payload."""
    if not isinstance(value, Mapping):
        raise PitIdentityError("PIT snapshot identity must be an object")
    keys = (
        "schema",
        "snapshot_id",
        "version",
        "manifest_sha256",
        "identity_hash",
        "datasets",
        "universe_dataset",
        "industry_dataset",
        "corporate_action_dataset",
    )
    return {key: _json_safe(value[key]) for key in keys if key in value}


def _role_dataset_identity(datasets: Mapping[str, Any], role: str) -> dict[str, Any] | None:
    for name, identity in datasets.items():
        folded = str(name).casefold()
        if role in folded or (role == "corporate_action" and "corporate" in folded):
            return {"name": str(name), **dict(identity)}
    return None


def pit_snapshot_from_root(
    root: str | Path, *, snapshot_id: str = "", expected_version: str = "", verify_content: bool = False
) -> dict[str, Any]:
    manifest_path, dataset_base, pointer = _manifest_location(Path(root), snapshot_id=snapshot_id)
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PitIdentityError(f"PIT snapshot manifest is invalid: {manifest_path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise PitIdentityError(f"PIT snapshot manifest must be an object: {manifest_path}")

    identity = pit_snapshot_identity(payload, pointer=pointer)
    selected_id = str(snapshot_id or pointer.get("snapshot_id") or pointer.get("dataset_id") or "").strip()
    if selected_id and identity["snapshot_id"] != selected_id:
        raise PitIdentityError(
            f"PIT snapshot id mismatch: requested={selected_id!r} actual={identity['snapshot_id']!r}"
        )
    if expected_version and identity["version"] != str(expected_version).strip():
        raise PitIdentityError(
            f"PIT snapshot version mismatch: expected={expected_version!r} actual={identity['version']!r}"
        )
    pointer_manifest = (
        str(pointer.get("manifest_sha256") or pointer.get("canonical_manifest_sha256") or "").strip().casefold()
    )
    if pointer_manifest and pointer_manifest != identity["manifest_sha256"]:
        raise PitIdentityError("PIT current pointer manifest identity mismatch")

    datasets = payload["datasets"]
    paths: dict[str, str] = {}
    for raw_name, raw_dataset in sorted(datasets.items(), key=lambda item: str(item[0]).casefold()):
        if not isinstance(raw_dataset, Mapping):
            raise PitIdentityError(f"PIT dataset entry must be an object: {raw_name!r}")
        raw_path = str(raw_dataset.get("path") or raw_dataset.get("file") or "").strip()
        if not raw_path:
            raise PitIdentityError(f"PIT dataset path is missing: {raw_name!r}")
        path = _safe_child(dataset_base, raw_path, label=f"dataset {raw_name}")
        if not path.is_file():
            raise PitIdentityError(f"PIT dataset file is missing: {path}")
        declared = str(raw_dataset.get("sha256") or raw_dataset.get("file_sha256") or "").strip().casefold()
        if verify_content:
            if len(declared) != 64:
                raise PitIdentityError(f"PIT dataset hash is missing: {raw_name!r}")
            actual = _sha256_file(path)
            if actual != declared:
                raise PitIdentityError(
                    f"PIT dataset hash mismatch: dataset={raw_name!r} declared={declared} actual={actual}"
                )
        paths[str(raw_name)] = str(path)

    identity = dict(identity)
    identity["manifest_path"] = str(manifest_path)
    identity["dataset_base"] = str(dataset_base)
    identity["dataset_paths"] = paths
    identity["content_verified"] = bool(verify_content)
    return identity


def pit_snapshot_identity_from_config(cfg: Any | None, *, verify_content: bool = False) -> dict[str, Any] | None:
    root, snapshot_id, version = _configured_pit_values(cfg)
    if not root:
        if snapshot_id or version:
            raise PitIdentityError("PIT snapshot id/version requires an explicit PIT_SNAPSHOT_ROOT")
        return None
    root_path = Path(root).expanduser()
    if not root_path.is_absolute():
        repo_root = getattr(getattr(cfg, "paths", None), "repo_root", None)
        if repo_root is None:
            repo_root = getattr(cfg, "repo_root", None)
        root_path = (Path(repo_root) if repo_root is not None else Path.cwd()) / root_path
    return pit_snapshot_from_root(
        root_path, snapshot_id=snapshot_id, expected_version=version, verify_content=verify_content
    )


__all__ = [
    "PIT_IDENTITY_SCHEMA_VERSION",
    "PitIdentityError",
    "canonical_pit_manifest_payload",
    "pit_snapshot_from_root",
    "pit_snapshot_identity",
    "pit_snapshot_identity_from_config",
    "stable_pit_snapshot_identity",
]
